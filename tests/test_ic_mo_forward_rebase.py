import copy,json,sqlite3,zlib,unittest,tempfile,datetime as dt,subprocess
from pathlib import Path
from unittest.mock import Mock
from ic_mo_forward_rebase import rebase
import ic_mo_simulation as sim
import ic_mo_update as u
ROOT=Path(__file__).resolve().parents[1]
class Rebase(unittest.TestCase):
 def test_terminal_equals_forward(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());self.assertEqual(p['simulation']['state'],p['history_refresh']['terminal_state']);self.assertIsNone(p['preview']);self.assertIsNone(p['simulation']['pending']);self.assertEqual(p['simulation']['events'][0]['trades'],[]);self.assertEqual(p['simulation']['origin'],'iv30_history_terminal');self.assertEqual(p['simulation']['holdings'],u.holdings(p['simulation']['state'],p['previous_signal']))
 def test_archive_and_no_replay(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());saved=copy.deepcopy(p);self.assertFalse(rebase(p,'later'));self.assertEqual(p,saved)
  path=ROOT/p['forward_rebase']['old_packet'];db=sqlite3.connect(ROOT/p['history_refresh']['database']);raw=db.execute("SELECT body FROM snapshots WHERE key='before-forward-rebase-20261201'").fetchone()[0];self.assertEqual(zlib.decompress(raw),path.read_bytes());self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
 def test_next_valid_preview_then_close_no_double_trade(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());q=copy.deepcopy(p['previous_signal']);q.update(date='2026-12-02',asof='2026-12-02T14:45:00+08:00',delta_kind='implied-intraday');q['atm_iv']={'value':.28,'kind':'mid'}
  self.assertTrue(sim.preview(p,q,u.holdings,q['asof']));after=copy.deepcopy(p['simulation']['state']);self.assertFalse(sim.preview(p,q,u.holdings,q['asof']));q['delta_kind']='official';q['asof']='2026-12-02T15:00:00+08:00';self.assertTrue(sim.review(p,q,u.holdings,q['asof']));self.assertEqual(after['futures'],p['simulation']['state']['futures']);self.assertEqual(after['options'],p['simulation']['state']['options']);self.assertEqual(p['simulation']['events'][-1]['trades'],[])
 def test_close_idempotent(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes())
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'data').mkdir();f=root/'data/ic_mo_strategy.json';f.write_text(json.dumps(p));old=f.read_bytes();r=u.run(root,'close',now=dt.datetime.fromisoformat('2026-12-01T19:00:00+08:00'),get=Mock(side_effect=AssertionError('no fetch')));self.assertEqual(r['state'],'already_current');self.assertEqual(old,f.read_bytes())
 def test_ui_only_new_position_and_no_old_preview(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');let s=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.v={set:p=>PACK=p,render};');const els={},c={Intl,Date,console,document:{getElementById:id=>els[id]||(els[id]={})},window:{uiEsc:s=>String(s??''),readJSON:async p=>JSON.parse(fs.readFileSync(p.split('?')[0]))}};vm.createContext(c);vm.runInContext(s,c);const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json'));c.v.set(p);c.v.render();const h=els.icDynamic.innerHTML;assert(h.includes('MO2612-P-6300'));assert(h.includes('131.30'));assert(h.includes('simulation-position'));assert(h.includes('（Delta '));assert(!h.includes('最近模拟执行'));assert(!h.includes('data-signal="preview"'));assert(h.includes('暂无预判'));assert(h.includes('近ATM隐波'));assert(!h.includes('不重置前向执行仓位'));console.log('new-state UI verified')'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
if __name__=='__main__':unittest.main()
