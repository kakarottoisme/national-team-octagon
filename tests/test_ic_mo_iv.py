import copy,datetime as dt,json,math,subprocess,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import ic_mo_engine as e
import ic_mo_iv as iv
import ic_mo_update as u
import ic_mo_simulation as sim

ROOT=Path(__file__).resolve().parents[1]
class IVGate(unittest.TestCase):
 def setup_case(self,count=0):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());s=copy.deepcopy(p['simulation']['state']);q=copy.deepcopy(p['previous_signal']);q['date']='2026-12-02';q['asof']='2026-12-02T14:45:00+08:00';q['atm_iv']={'value':.29,'kind':'mid'}
  code=next(iter(s['options']));s['options']={code:count} if count else {};s['batches']={k:v for k,v in s['batches'].items() if k not in q['options']}
  if count:s['batches'][code]=[{'date':'2026-12-01','qty':count,'price':200,'source':'seed'}]
  s['fprev']={k:q['futures'][k]['close'] for k in s['futures']};return s,q
 def test_black_inverse_and_pair(self):
  F=6200;spot=6190;k=6200;t=30/365;chain={f'MO2701-{cp}-6200':{'days':30,'strike':k,'settle':iv.black(F,k,t,.28,cp)} for cp in ('C','P')}
  z=iv.atm_proxy(chain,spot);self.assertAlmostEqual(z['value'],.28,places=9);self.assertAlmostEqual(z['forward'],F,places=9);self.assertEqual(len(z['contracts']),2)
  chain.pop('MO2701-C-6200');self.assertIsNone(iv.atm_proxy(chain,spot)['value'])
 def test_threshold_strict_no_exemptions(self):
  for value,want in [(.299999,True),(.30,False),(.31,False),(None,False),(0,False),(float('nan'),False)]:
   self.assertEqual(iv.policy({'date':'2026-12-02','atm_iv':{'value':value}})['allowed'],want)
  self.assertTrue(iv.policy({'date':'2026-12-01'})['allowed'])
  self.assertFalse(iv.policy({'date':'2026-12-02','atm_iv':{'value':.25,'crosscheck_disagrees':True}})['allowed'])
 def test_low_identical_to_ungated_and_input_immutable(self):
  s,q=self.setup_case();old=copy.deepcopy(s);ns,tr=e.step(s,q,q,q['date']);control,ct=e.step(s,q,q,q['date'],iv_gate=False);self.assertEqual(ns,control);self.assertEqual(tr['trades'],ct['trades']);self.assertEqual(s,old);self.assertTrue(any(t['asset']=='option' and t['quantity']>0 for t in tr['trades']))
 def test_high_and_missing_no_buys_ic_unchanged(self):
  for value in [.30,.45,None]:
   s,q=self.setup_case();q['atm_iv']['value']=value;ns,tr=e.step(s,q,q,q['date']);control,ct=e.step(s,q,q,q['date'],iv_gate=False)
   self.assertEqual(ns['futures'],control['futures']);self.assertFalse(ns['options']);self.assertEqual(tr['put']['target'],0);self.assertIn('暂停',tr['put']['reason']);self.assertFalse(any(t['asset']=='option' and t['quantity']>0 for t in tr['trades']))
 def test_sell_and_roll_not_blocked(self):
  s,q=self.setup_case(20);q['atm_iv']['value']=.40;ns,tr=e.step(s,q,q,q['date']);self.assertTrue(any(t['asset']=='option' and t['quantity']<0 for t in tr['trades']))
  held=next(iter(s['options']));q['options'][held]['days']=10;ns,tr=e.step(s,q,q,q['date']);self.assertNotIn(held,ns['options']);self.assertTrue(any(t['tag']=='put_roll_or_flat' for t in tr['trades']));self.assertFalse(any(t['asset']=='option' and t['quantity']>0 for t in tr['trades']))
 def test_open_correction_gate_and_sells(self):
  s,q=self.setup_case(12);q['atm_iv']['value']=.4;p={'simulation':{'state':s,'events':[],'pending':{'signal_date':'2026-12-01','ic_target':copy.deepcopy(s['futures']),'mo_target':{next(iter(s['options'])):15},'record':{k:s[k] for k in ['b','c','d','cinfo','cool']}}}}
  sim.correct(p,q);self.assertEqual(p['simulation']['state']['options'],s['options']);self.assertEqual(sum(p['simulation']['iv_cancelled_correction']['buys'].values()),3);self.assertIsNone(p['simulation']['pending'])
  p['simulation']['events']=[];p['simulation']['pending']={'signal_date':'2026-12-01','ic_target':copy.deepcopy(s['futures']),'mo_target':{next(iter(s['options'])):11},'record':{k:s[k] for k in ['b','c','d','cinfo','cool']}};sim.correct(p,q);self.assertEqual(sum(p['simulation']['state']['options'].values()),11)
 def test_iv_live_same_structure_and_staleness(self):
  now=dt.datetime.fromisoformat('2026-12-02T14:45:00+08:00');base={'options':{'MO2701-P-6200':{'strike':6200,'expiry':'2027-01-01'}}}
  def get(url,**kw):
   rows=[]
   for symbol in url.split('=')[1].split(','):
    cp='C' if 'C' in symbol else 'P';px=iv.black(6200,6200,30/365,.28,cp);a=['0']*42;a[1]=str(px-.2);a[3]=str(px+.2);a[2]=str(px);a[32]=now.isoformat(sep=' ');rows.append('var hq_str_'+symbol+'="'+','.join(a)+'";')
   return '\n'.join(rows).encode()
  proxy,end=u.live_atm_iv(base,6190,now,get);self.assertAlmostEqual(proxy['value'],.28,places=8);self.assertFalse(proxy['crosscheck_disagrees']);self.assertEqual(len(proxy['quotes']),2)
  with self.assertRaisesRegex(ValueError,'窗口'):u.live_atm_iv(base,6190,now,get,clock=lambda:now.replace(hour=15,minute=0))
  proxy,_=u.live_atm_iv(base,6190,now,get,clock=lambda:now+dt.timedelta(seconds=181));self.assertIsNone(proxy['value']);self.assertTrue(proxy['crosscheck_disagrees'])
 def test_policy_activation_idempotent_no_history_or_holdings_change(self):
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());p.pop('policy',None);saved=copy.deepcopy(p);snap=copy.deepcopy(p['previous_signal']);snap['atm_iv']={'value':.28,'kind':'settle'}
  with patch.object(u,'fetch_official_snapshot',return_value=(b'csv',snap,{'sha256':'test'})):self.assertTrue(u.activate_rule(p,dt.datetime.fromisoformat('2026-12-01T18:00:00+08:00')))
  for key in ['close','preview','history','state','simulation','signal_history']:self.assertEqual(p[key],saved[key])
  with patch.object(u,'fetch_official_snapshot') as fetch:self.assertFalse(u.activate_rule(p,dt.datetime.now(u.TZ)));fetch.assert_not_called()
 def test_legacy_audit_explicit_ungated(self):
  src=(ROOT/'ic_mo_update.py').read_text();self.assertIn("step(state,packet['previous_signal'],snap,ds,iv_gate=False)",src)
 def test_ui_two_renderers_and_rules(self):
  js=(ROOT/'ic_mo_panel.js').read_text().strip();html=(ROOT/'futures-preview.html').read_text();start=html.index('/* Only the current-signal');end=html.index('})();',start)+5;self.assertEqual(html[start:end].strip(),js)
  self.assertIn('近ATM隐波低于30%',html);self.assertIn('无首次或季度豁免',html);self.assertIn('moGate(preview)',js);self.assertIn('且近ATM隐波 &lt;30%',js)

if __name__=='__main__':unittest.main()
