import copy
import hashlib
import json
import sqlite3
import subprocess
import unittest
import zlib
from pathlib import Path

import ic_mo_b01_upgrade as upgrade
import ic_mo_engine as engine
import ic_mo_forward_watch as watch
import ic_mo_simulation as sim

ROOT = Path(__file__).resolve().parents[1]


class B01Upgrade(unittest.TestCase):
    def setUp(self):
        self.packet = json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes())
        self.before = (ROOT/upgrade.BEFORE).read_bytes()
        self.source = json.loads(self.before)
        self.book = json.loads((ROOT/upgrade.ARCHIVE).read_bytes())

    def test_archive_and_rule(self):
        h = self.packet['history_refresh']
        self.assertEqual(h['before_sha256'], hashlib.sha256(self.before).hexdigest())
        self.assertEqual(h['rule_version'], self.book['rule_version'])
        self.assertEqual(h['rule_version'], upgrade.VERSION)
        self.assertEqual(engine.CFG, dict(self.source['config'], day_buy_lots=10, day_sell_lots=20))
        self.assertEqual(engine.CFG['all_option_lots'], 60)
        rows = self.book['rows']
        self.assertEqual((len(rows), len({r['date'] for r in rows})), (1059, 1059))
        self.assertEqual(sum(len(r['trades']) for r in rows), 945)
        self.assertAlmostEqual(rows[-1]['equity'], 13995595, places=4)
        for r in rows:
            trades = [t for t in r['trades'] if t['asset'] == 'option' and t['tag'] != 'expiry_cash']
            self.assertLessEqual(sum(max(0,t['quantity']) for t in trades), 10)
            self.assertLessEqual(sum(max(0,-t['quantity']) for t in trades), 20)
            self.assertFalse(any(t['code'] in r['rolling_exits'] and t['quantity'] > 0 for t in trades))
        with sqlite3.connect(ROOT/upgrade.DATABASE) as db, sqlite3.connect(ROOT/self.source['history_refresh']['database']) as old:
            for table in ('rule_versions','snapshots','history'):
                self.assertTrue(set(old.execute('SELECT * FROM '+table)) <= set(db.execute('SELECT * FROM '+table)))
            self.assertEqual(db.execute('SELECT count(*) FROM history WHERE version=?',(upgrade.VERSION,)).fetchone()[0], 1059)
            self.assertEqual(zlib.decompress(db.execute("SELECT body FROM snapshots WHERE key='before-b10s20-rx-upgrade'").fetchone()[0]), self.before)

    def test_chronology_and_handoff(self):
        p = self.packet
        day = self.book['rows'][-1]['date']
        state = p['history_refresh']['terminal_state']
        self.assertEqual(state['date'], day)
        self.assertEqual(state['batches'], self.book['rows'][-1]['batches'])
        if p['latest'] == day and p['simulation']['state']['date'] == day:
            self.assertEqual(p['simulation']['state'], state)
            self.assertEqual(p['state'], state)
            self.assertFalse(p['simulation']['events'][0]['trades'])
            self.assertIsNone(p['simulation']['pending'])
        for phase in ('close', 'preview'):
            entry = next(x for x in p['signal_history'] if x['phase']==phase and x['snapshot_meta']['date']==day)
            prior = self.source[phase]
            self.assertEqual(entry['display_published_at'], prior.get('display_published_at', prior['published_at']))
            self.assertEqual(entry['reference_time'], prior['reference_time'])
            self.assertNotEqual(entry['display_published_at'], entry['strategy_recomputed_at'])
        self.assertEqual(p[watch.KEY]['version'], watch.VERSION)
        self.assertEqual(set(p[watch.KEY]['books']), set(watch.VARIANTS))
        self.assertEqual(p[watch.KEY]['seed']['state'], state)
        self.assertEqual(p[watch.KEY]['prior_observation']['seed_sha256'], self.source[watch.KEY]['seed']['sha256'])

    def test_open_and_preview_share_buy_cap(self):
        q = copy.deepcopy(self.source['previous_signal'])
        q.update(date='2026-12-04', asof='2026-12-04T09:35:00+08:00', atm_iv={'value':.28})
        state = copy.deepcopy(self.packet['history_refresh']['terminal_state'])
        state.update(cash=25e6, equity=25e6, peak=25e6)
        code = next(iter(state['options']))
        q['options'][code].update(volume=100000, prior_volume=100000, days=14)
        p = {'simulation':{'state':state,'events':[],'pending':{'signal_date':state['date'],
            'ic_target':state['futures'],'mo_target':{code:40},'record':{k:state[k] for k in ('b','c','d','cinfo','cool')}}}}
        self.assertTrue(sim.correct(p,q))
        after = p['simulation']['state']
        self.assertEqual(after['option_day_usage']['buy'], 10)
        _, r = sim.record(after,q,'preview')
        self.assertEqual(r['option_day_usage']['buy'], 10)
        self.assertFalse(any(t['asset']=='option' and t['quantity']>0 for t in r['trades']))

    def test_current_html_and_independent_history(self):
        js = r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.test={set:p=>PACK=p,versionedHistory,render,orderTable};');
const els={},c={Intl,Date,document:{getElementById:id=>els[id]||(els[id]={})},window:{uiEsc:s=>String(s??''),readJSON:async p=>JSON.parse(fs.readFileSync(p.split('?')[0],'utf8'))}};
vm.createContext(c);vm.runInContext(source,c);
(async()=>{const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json'));c.test.set(p);c.test.render();
const html=els.icDynamic.innerHTML;assert(html.includes('每日买入≤10张 · 卖出≤20张'));assert(html.includes('退出且不得补买'));assert(html.includes('A 网格'));assert(html.includes('保证金（12%）'));
const head=fs.readFileSync('dashboard.html','utf8'),child=fs.readFileSync('futures-preview.html','utf8');assert(head.includes("'futures-preview.html':'b01-b10s20-20261203'"));assert(child.includes('ic_mo_panel.js?v=b01-b10s20-20261203'));assert(child.includes('全日买入≤10张、卖出≤20张分别累计'));
for(const rec of [p.close,p.preview].filter(x=>x?.strategy_recomputed_at)){const text=c.test.orderTable(rec,rec.phase);assert(text.includes(rec.display_published_at.slice(0,19).replace('T',' ')));assert(!text.includes(rec.strategy_recomputed_at.slice(0,19).replace('T',' ')));}
await c.test.versionedHistory();const body=els.expectedHistoryBody;assert(body.innerHTML.includes('买10／卖20'));c.window.icmoHistoryPage('trades',2);c.window.icmoHistoryTab('daily');c.window.icmoHistoryDate('2026-07-08');assert(body.innerHTML.includes('2026-07-08" class="history-selected"'));c.window.icmoHistoryTab('trades');assert(body.innerHTML.includes('第 3/'));})().catch(e=>{console.error(e);process.exitCode=1});'''
        out = subprocess.run(['node','-e',js],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(out.returncode, 0, out.stdout+out.stderr)
