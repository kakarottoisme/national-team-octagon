import copy,datetime as dt,json,tempfile,unittest,subprocess
from pathlib import Path
from unittest.mock import Mock
import ic_mo_simulation as s
import ic_mo_update as u
ROOT=Path(__file__).resolve().parents[1]
class Simulation(unittest.TestCase):
 def packet(self):return json.loads((ROOT/'data/ic_mo_archive/before-forward-rebase-20261201.json').read_text())
 def test_migration_preserves_legacy_and_saved_preview(self):
  p=self.packet();sim=p['simulation'];self.assertEqual(sim['preview_executed'],p['preview']['snapshot']['date']);self.assertEqual(sim['state']['options'],p['preview']['mo_target']);self.assertEqual(len([x for x in sim['events'] if x['phase']=='preview']),1)
  for t in p['preview']['trades']:self.assertEqual(t['price'],p['preview']['snapshot']['options'][t['code']]['close'])
 def test_idempotent_preview_and_close_independence(self):
  p=self.packet();before=copy.deepcopy(p);self.assertFalse(s.preview(p,p['preview']['snapshot'],u.holdings,p['preview']['published_at']));self.assertEqual(p,before)
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'data').mkdir();f=root/'data/ic_mo_strategy.json';f.write_text(json.dumps(p));raw=f.read_bytes();clock=dt.datetime.fromisoformat(p['preview']['published_at']);get=Mock(side_effect=AssertionError('no fetch'))
   self.assertEqual(u.run(root,'preview',now=clock,get=get)['state'],'already_current');self.assertEqual(raw,f.read_bytes())
 def test_review_does_not_trade_and_correction_uses_only_gap(self):
  p=self.packet();sim=p['simulation'];snap=copy.deepcopy(p['preview']['snapshot']);snap['delta_kind']='official';snap['asof']=snap['date']+'T15:00:00+08:00';sim['reviewed_date']=None;sim['pending']=None
  old=copy.deepcopy(sim['state']);self.assertTrue(s.review(p,snap,u.holdings,snap['asof']));self.assertEqual(old['futures'],sim['state']['futures']);self.assertEqual(old['options'],sim['state']['options']);self.assertEqual(sim['events'][-1]['trades'],[])
  self.assertFalse(s.review(p,snap,u.holdings,snap['asof']))
  # Controlled target deliberately one IC hand lower, one Put lower. No new strategy signal.
  sim['pending']={'signal_date':snap['date'],'ic_target':{k:n-1 for k,n in old['futures'].items()},'mo_target':{k:n-1 for k,n in old['options'].items()},'record':{k:old[k] for k in ('b','c','d','cinfo','cool')}}
  opened=copy.deepcopy(snap);day=u.next_session(dt.date.fromisoformat(snap['date']));opened.update(date=day.isoformat(),asof=day.isoformat()+'T09:30:00+08:00')
  for q in opened['options'].values():q['volume']=100000
  self.assertTrue(s.correct(p,opened));ts=sim['events'][-1]['trades'];self.assertEqual(len(ts),2);self.assertEqual({t['asset'] for t in ts},{'future','option'});self.assertTrue(all(t['quantity']==-1 for t in ts));self.assertIsNone(sim['pending']);self.assertFalse(s.correct(p,opened))
  for k,n in sim['state']['futures'].items():self.assertEqual(n,sum(z['qty'] for z in sim['state']['batches'][k]))
  for k,n in sim['state']['options'].items():self.assertEqual(n,sum(z['qty'] for z in sim['state']['batches'][k]))
 def test_target_quantity_identical_no_correction(self):
  p=self.packet();sim=p['simulation'];snap=p['preview']['snapshot'];sim['before_day']={'date':snap['date'],'state':copy.deepcopy(sim['state'])};sim['reviewed_date']=None;sim['pending']=None
  _,r=s.record(sim['state'],snap,'close');sim['state']['futures']=copy.deepcopy(r['ic_target']);sim['state']['options']=copy.deepcopy(r['mo_target']);s.review(p,snap,u.holdings,snap['asof']);self.assertIsNone(sim['pending'])
 def test_fifo_preserves_timestamp_when_added_batch_partly_sold(self):
  bs={'X':[{'date':'old','price':10,'qty':2,'source':'old'}]};ts=[{'date':'new','asof':'new-time','signal_date':'new','phase':'preview','code':'X','quantity':3,'price':20,'tag':'buy'},{'date':'new','asof':'new-time','phase':'preview','code':'X','quantity':-4,'price':30,'tag':'sell'}]
  out=s.fifo(bs,ts);self.assertEqual(out['X'][0]['qty'],1);self.assertEqual(out['X'][0]['asof'],'new-time');self.assertEqual(bs['X'][0]['qty'],2)
 def test_missing_open_blocks_without_fake_fill(self):
  p=self.packet();sim=p['simulation'];state=sim['state'];day=u.next_session(dt.date.fromisoformat(state['date']));snap=copy.deepcopy(p['preview']['snapshot']);snap.update(date=day.isoformat(),asof=day.isoformat()+'T09:30:00+08:00');code=next(iter(state['options']));snap['options'][code]['close']=0
  sim['pending']={'signal_date':state['date'],'ic_target':copy.deepcopy(state['futures']),'mo_target':copy.deepcopy(state['options']),'record':{k:state[k] for k in ('b','c','d','cinfo','cool')}}
  before=copy.deepcopy(sim['state'])
  self.assertFalse(s.correct(p,snap))
  self.assertEqual(before,sim['state'])
 def test_ui_both_signals_persist_and_only_simulation_batches(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');let code=fs.readFileSync('ic_mo_panel.js','utf8');code=code.replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.check={set:p=>PACK=p,render};');let elements={};let ctx={window:{uiEsc:s=>String(s??'')},document:{getElementById:id=>elements[id]||(elements[id]={})},Intl,Date,console};vm.createContext(ctx);vm.runInContext(code,ctx);let p=JSON.parse(fs.readFileSync('data/ic_mo_archive/before-forward-rebase-20261201.json'));delete p.history_refresh;p.preview.rule_version=p.rule_version;ctx.check.set(p);ctx.check.render();const a=elements.icDynamic.innerHTML;assert(a.includes('data-signal="close"'));assert(a.includes('data-signal="preview"'));assert(a.includes('模拟执行仓位'));assert.strictEqual((a.match(/simulation-batches/g)||[]).length,2);assert(elements.icmoStamp.textContent.includes(p.close.snapshot.date));assert(elements.expectedHistoryBody.innerHTML.includes('MO'));assert(elements.expectedHistoryBody.innerHTML.includes('IC'));let old=p.close.snapshot.date;p.preview=null;ctx.check.render();assert(elements.icmoStamp.textContent.includes(old));assert(!elements.icDynamic.innerHTML.includes('data-signal="preview"'));console.log('UI independent timestamps/FIFO panes/IC-MO history passed');'''
  x=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True);self.assertEqual(x.returncode,0,x.stdout+x.stderr)
if __name__=='__main__':unittest.main()
