import copy,datetime as dt,hashlib,json,sqlite3,subprocess,tempfile,unittest,zlib
from pathlib import Path
from unittest.mock import patch,Mock
import ic_mo_engine as e
import ic_mo_iv as iv
import ic_mo_simulation as sim
import ic_mo_update as u
import ic_mo_capacity_upgrade as upgrade
ROOT=Path(__file__).resolve().parents[1]
class CapacityUpgrade(unittest.TestCase):
 def packet(self):return json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes())
 def case(self):
  p=self.packet();s=copy.deepcopy(p['simulation']['state']);q=copy.deepcopy(p['previous_signal']);q['date']='2026-12-03';q['asof']=q['date']+'T14:45:00+08:00';q['mo_iv_gate_enabled']=True;q['atm_iv']={'value':.29}
  s.pop('option_day_usage',None);s['rolling_exits']=[];s['cash']=s['equity']=30e6;s['peak']=30e6
  old=next(iter(s['options']));s['options']={old:60};s['batches'][old]=[{'date':'2026-12-02','qty':60,'price':100,'source':'seed'}];q['options'][old].update(days=10,volume=100000,prior_volume=100000)
  for v in q['options'].values():v['volume']=v['prior_volume']=100000
  return s,q,old
 def test_cfg_only_authorized_parameters_changed(self):
  old=json.loads((ROOT/upgrade.BEFORE).read_bytes())['config'];new=self.packet()['config'];removed=old.pop('day_lots');self.assertEqual(removed,30);new.pop('day_buy_lots');new.pop('day_sell_lots');self.assertEqual(old,new)
  self.assertEqual(e.CFG['day_buy_lots'],30);self.assertEqual(e.CFG['day_sell_lots'],60);self.assertNotIn('day_lots',e.CFG);self.assertEqual(iv.EFFECTIVE_DATE,'2026-12-02')
 def test_sell60_and_buy30_independent_not_aggregate(self):
  s,q,old=self.case();before=copy.deepcopy(s);after,r=e.step(s,q,q,q['date']);buys=sum(t['quantity'] for t in r['trades'] if t['asset']=='option' and t['quantity']>0);sells=sum(-t['quantity'] for t in r['trades'] if t['asset']=='option' and t['quantity']<0)
  self.assertEqual(sells,60);self.assertGreater(buys,0);self.assertLessEqual(buys,30);self.assertNotIn(old,after['options']);self.assertIn(old,after['rolling_exits']);self.assertEqual(s,before)
 def test_partial_and_zero_capacity_persistent_no_rebuy(self):
  for volume,sold in [(500,5),(0,0)]:
   s,q,old=self.case();s['options'][old]=30;s['batches'][old][0]['qty']=30;q['options'][old]['volume']=volume;q['options'][old]['delta']=-.1
   after,r=e.step(s,q,q,q['date']);self.assertEqual(after['options'][old],30-sold);self.assertIn(old,after['rolling_exits']);self.assertFalse(any(t['quantity']>0 and t['code']==old for t in r['trades']));self.assertEqual(r['put']['reason'],'滚动退出旧约不得重新补买')
   q['date']='2026-12-04';q['options'][old].update(days=20,volume=100000,prior_volume=100000)
   second,r2=e.step(after,q,q,q['date']);self.assertFalse(any(t['quantity']>0 and t['code']==old for t in r2['trades']));self.assertIn(old,second['rolling_exits'])
 def test_correct_and_preview_share_daily_usage_and_contract_participation(self):
  s,q,old=self.case();s['options'][old]=10;s['batches'][old][0]['qty']=10;q['options'][old]['days']=20
  p={'simulation':{'state':s,'events':[],'pending':{'signal_date':'2026-12-02','ic_target':copy.deepcopy(s['futures']),'mo_target':{old:40},'record':{k:s[k] for k in ('b','c','d','cinfo','cool')}}}}
  self.assertTrue(sim.correct(p,q));after=p['simulation']['state'];self.assertEqual(after['option_day_usage']['buy'],30)
  _,r=sim.record(after,q,'preview');self.assertFalse(any(t['asset']=='option' and t['quantity']>0 for t in r['trades']));self.assertEqual(r['option_day_usage']['buy'],30)
  q['date']='2026-12-04';q['asof']=q['date']+'T14:45:00+08:00';_,r=sim.record(after,q,'preview');self.assertLessEqual(r['option_day_usage']['buy'],30)
 def test_open_correct_rolling_cancel_and_review_marker_inherit(self):
  s,q,old=self.case();s['options'][old]=10;s['batches'][old][0]['qty']=10
  p={'simulation':{'state':s,'events':[],'pending':{'signal_date':'2026-12-02','ic_target':copy.deepcopy(s['futures']),'mo_target':{old:20},'record':{k:s[k] for k in ('b','c','d','cinfo','cool')}}}}
  sim.correct(p,q);self.assertEqual(p['simulation']['state']['options'][old],10);self.assertIsNone(p['simulation']['pending']);self.assertIn(old,p['simulation']['state']['rolling_exits']);self.assertEqual(p['simulation']['rolling_cancelled_correction']['buys'][old],10)
  s,q,old=self.case();q['options'][old]['volume']=0;p={'simulation':{'state':s,'before_day':{'date':q['date'],'state':copy.deepcopy(s)},'reviewed_date':None,'preview_executed':None,'pending':None,'events':[]}}
  sim.review(p,q,u.holdings,q['asof']);self.assertIn(old,p['simulation']['state']['rolling_exits']);self.assertEqual(p['simulation']['events'][-1]['trades'],[])
 def test_new_version_history_complete_archive_and_terminal(self):
  p=self.packet();m=p['history_refresh'];book=json.loads((ROOT/m['path']).read_bytes());self.assertEqual(p['rule_version'],upgrade.VERSION);self.assertEqual(m['rule_version'],book['rule_version']);self.assertEqual(len(book['rows']),1058);self.assertEqual(book['rows'][-1]['date'],'2026-12-02');self.assertEqual(book['rows'][-1]['equity'],p['simulation']['state']['equity']);self.assertEqual(p['state'],p['simulation']['state']);self.assertEqual(p['simulation']['state'],m['terminal_state']);self.assertIsNone(p['preview']);self.assertIsNone(p['simulation']['pending']);self.assertFalse(p['simulation']['events'][0]['trades']);self.assertEqual(p['simulation']['holdings'],u.holdings(p['simulation']['state'],p['previous_signal']))
  self.assertEqual(hashlib.sha256((ROOT/m['before_packet']).read_bytes()).hexdigest(),m['before_sha256']);self.assertFalse(upgrade.migrate(copy.deepcopy(p),m['terminal_state'],book['rows'],'later'))
  before=json.loads((ROOT/m['before_packet']).read_bytes());db=sqlite3.connect(ROOT/m['database']);old=sqlite3.connect(ROOT/before['history_refresh']['database']);self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
  for table in ('rule_versions','snapshots','history'):
   existing=old.execute('SELECT * FROM '+table).fetchall();updated=db.execute('SELECT * FROM '+table).fetchall();self.assertTrue(set(existing)<=set(updated))
  self.assertEqual(db.execute('SELECT count(*) FROM history WHERE version=?',(upgrade.VERSION,)).fetchone()[0],1058)
  self.assertEqual(zlib.decompress(db.execute("SELECT body FROM snapshots WHERE key='before-b30s60-rx-upgrade'").fetchone()[0]),(ROOT/m['before_packet']).read_bytes());db.close();old.close()
 def test_old_version_run_refused_and_upgrade_idempotent_no_fetch(self):
  old=json.loads((ROOT/upgrade.BEFORE).read_bytes());p=self.packet()
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'data').mkdir();f=root/'data/ic_mo_strategy.json';f.write_bytes(json.dumps(old).encode())
   with self.assertRaisesRegex(ValueError,'版本未升级'):u.run(root,'close',now=dt.datetime.fromisoformat('2026-12-02T18:00:00+08:00'),get=Mock(side_effect=AssertionError('network')))
   f.write_bytes(json.dumps(p).encode());raw=f.read_bytes();self.assertEqual(u.run(root,'close',now=dt.datetime.fromisoformat('2026-12-02T18:00:00+08:00'),get=Mock(side_effect=AssertionError('network')))['state'],'already_current');self.assertEqual(raw,f.read_bytes())
 def test_frontend_rules_current_history_live_merge_and_tabs(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');let src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.test={set:p=>PACK=p,versionedHistory,render,canAddPut,moThreshold,putCosts,state:()=>HISTORY_VIEW};');const elements={},c={Intl,Date,console,document:{getElementById:id=>elements[id]||(elements[id]={})},window:{uiEsc:s=>String(s??''),readJSON:async p=>JSON.parse(fs.readFileSync(p.split('?')[0],'utf8'))}};vm.createContext(c);vm.runInContext(src,c);(async()=>{let p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json'));let original=JSON.stringify(p);c.test.set(p);c.test.render();let t=elements.icDynamic.innerHTML;assert(t.includes('每日买入≤30张 · 卖出≤60张'));assert(t.includes('退出且不得补买'));assert(t.includes('A 网格'));assert(t.includes('规则'));assert(t.includes('变化条件'));assert(t.includes('保证金（12%）'));assert(t.includes('data-advice="preview"'));assert(!t.includes('非真实账户'));await c.test.versionedHistory();assert(elements.expectedHistoryBody.innerHTML.includes('890笔'));c.window.icmoHistoryPage('trades',2);c.window.icmoHistoryTab('daily');c.window.icmoHistoryDate('2026-07-08');assert(elements.expectedHistoryBody.innerHTML.includes('2026-07-08" class="history-selected"'));c.window.icmoHistoryTab('trades');assert(elements.expectedHistoryBody.innerHTML.includes('第 3/9页'));assert.equal(JSON.stringify(p),original);let r=JSON.parse(JSON.stringify(p.close));r.snapshot.atm_iv={value:.29};r.put.iv_gate={enabled:true,allowed:true,value:.29};r.snapshot.options[r.put.code].days=10;assert(!c.test.canAddPut(r));assert(c.test.moThreshold(r).includes('不得补买'));assert(!c.test.putCosts(r).includes('空仓新建参考'));p.history_live=[{date:'2026-12-03',rule_version:p.rule_version,phase:'forward_close',equity:12345678,cash:12345678,futures:{},options:{},atm_iv:{value:.28},trades:[{asset:'option',code:'MO2612-P-6300',quantity:-1,price:100,fee:120,phase:'open_correction'}]}];c.window.icmoHistoryTab('daily');c.window.icmoHistoryDate('2026-12-03');assert(elements.expectedHistoryBody.innerHTML.includes('1,234.57 万'));c.window.icmoHistoryTab('trades');c.window.icmoHistoryPage('trades',0);assert(elements.expectedHistoryBody.innerHTML.includes('次日开盘校准'));assert(elements.expectedHistoryBody.innerHTML.includes('891笔'));console.log('rules, two independent pagers, selected historical date and forward history verified')})().catch(e=>{console.error(e);process.exitCode=1})'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
if __name__=='__main__':unittest.main()
