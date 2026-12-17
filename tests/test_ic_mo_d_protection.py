import copy
import datetime as dt
import json
import re
import subprocess
import unittest
from pathlib import Path

from ic_mo_d_protection_upgrade import prepare
from ic_mo_engine import d_protection_cap, step
from ic_mo_fees import FEE_POLICY
from ic_mo_iv import RULE_VERSION,D_PROTECTION_RULE_VERSION,record_version_matches
from ic_mo_simulation import main_variant, book_close
from ic_mo_update import TZ, holdings
from ic_mo_coordinator import ready
from ic_mo_history import append_live

ROOT=Path(__file__).resolve().parents[1]

class DLimit(unittest.TestCase):
    def test_boundary_and_unknown(self):
        d='2026-12-17'; key='MO2612-P-5000'; ic='IC2612'
        state={'date':d,'futures':{ic:4},'options':{key:4}}
        prior={'date':d,'asof':d+'T15:00:00+08:00','delta_kind':'official','futures':{ic:{'close':5000}},'options':{key:{'delta':-.4}},'index1000':5000}
        check=lambda s,q,allowed: d_protection_cap(s,q,{'enabled':True,'allowed':allowed},4)
        self.assertEqual(check(state,prior,False)['coverage'],.2)
        self.assertFalse(check(state,prior,False)['active'])
        prior['options'][key]['delta']=-.399
        self.assertEqual(check(state,prior,False)['applied_lots'],2)
        self.assertEqual(check(state,prior,True)['applied_lots'],4)
        self.assertIsNone(check(state,dict(prior, options={}),False)['coverage'])
        self.assertIsNone(check(state,dict(prior, delta_kind='implied-intraday'),False)['coverage'])
        self.assertIsNone(check(state,dict(prior, date='2026-12-16'),False)['coverage'])
        self.assertIsNone(check(dict(state,futures={}),prior,False)['coverage'])
        self.assertEqual(check(dict(state,options={}),prior,False)['coverage'],0)

    def test_forward_cutover_and_immutable_old_values(self):
        p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes()); day=p['latest']; at=dt.datetime.fromisoformat(day+'T21:00:00+08:00')
        if p['rule_version']==RULE_VERSION:
            old=copy.deepcopy(p);p=prepare(p,at)
            for k in ['close','preview','signal_history','simulation','history_refresh','history_live','state','forward_watch']:
                self.assertEqual(old[k],p[k],k)
        cut=p['d_protection_transition']; effective=cut['effective_date']
        self.assertTrue(ready(p,'close',day)); self.assertTrue(record_version_matches(p,D_PROTECTION_RULE_VERSION,effective));self.assertFalse(record_version_matches(p,RULE_VERSION,effective))
        self.assertEqual(main_variant(p,p['close']['snapshot'],{}) ,{})
        prior=p['simulation']['snapshot']; snap=copy.deepcopy(prior);snap.update(date=effective,asof=effective+'T15:00:00+08:00');snap['atm_iv']={'value':.40}
        sim=p['simulation']; st=sim['state']; st['d']=4; st['options']={}; st['batches']={k:v for k,v in st['batches'].items() if k in st['futures']};snap['index500']=snap['ma250']*.995
        st['equity']=st['cash']; self.assertIs(main_variant(p,snap,{})['d_protection_prior'],prior)
        prior_state=copy.deepcopy(st); self.assertTrue(book_close(p,snap,holdings,effective+'T16:31:00+08:00',{'fee_policy':FEE_POLICY}));rec=p['close'];
        self.assertEqual(rec['rule_version'],D_PROTECTION_RULE_VERSION);self.assertEqual(rec['d'],2);self.assertEqual(rec['d_protection']['raw_lots'],4)
        self.assertEqual(sim['state']['d'],4);self.assertEqual(sim['state']['danchor'],prior_state['danchor']);self.assertFalse(book_close(p,snap,holdings,effective+'T16:31:00+08:00'))
        append_live(p,snap); self.assertEqual(p['history_live'][-1]['d'],2)

    def test_versioned_entrance(self):
        dash=(ROOT/'dashboard.html').read_text(); page=(ROOT/'futures-preview.html').read_text()
        self.assertIn("'futures-preview.html':'icmo-d-protection-v1'",dash);self.assertIn('ic_mo_panel.js?v=icmo-d-protection-v1',page)
        js=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const script=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.check={get:(p,r)=>{PACK=p; return icCard(r,"close");}, setHistory:(p,h)=>{PACK=p;HISTORY=h;mergeHistoryRows();return HISTORY_ROWS.map(x=>x.date).join(",");}};');
const c={window:{uiEsc:s=>String(s??'')},document:{getElementById:()=>({})},Date,Intl};vm.createContext(c);vm.runInContext(script,c);
const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json'));p.d_protection_transition={previous_rule:'old',effective_date:'2026-12-18'};
let r={...p.close,d:2,d_protection:{active:true,coverage:.012,coverage_date:'2026-12-17',max_lots:2,iv_blocked:true}};
const html=c.check.get(p,r);assert(html.includes('收盘覆盖 1.2%')&&html.includes('D 临时上限 2 手'));
p.rule_version='new';p.history_live=[{date:'2026-12-17',rule_version:'old',phase:'forward_close'},{date:'2026-12-18',rule_version:'new',phase:'forward_close'},{date:'2026-12-19',rule_version:'stray',phase:'forward_close'}];
assert.equal(c.check.setHistory(p,{rule_version:'old',metrics:{end:'2026-12-08'},rows:[{date:'2026-12-08'}]}),'2026-12-18,2026-12-17,2026-12-08');'''
        p=subprocess.run(['node','-e',js],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
