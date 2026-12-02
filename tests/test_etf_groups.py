import copy,json,math,re,subprocess,unittest
from pathlib import Path
from unittest.mock import patch
from backend_common import ETF_GROUPS
from etf_groups import aggregate,fetch_leg,VERSION
ROOT=Path(__file__).resolve().parents[1]

class ETFGroupsTest(unittest.TestCase):
 def test_fixed_members(self):
  self.assertEqual(sum(len(c) for _,c in ETF_GROUPS),22)
  self.assertEqual(len({c for _,cs in ETF_GROUPS for c in cs}),22)
  self.assertIn('sz159949',dict(ETF_GROUPS)['创业板'])
  self.assertIn('sz159629',dict(ETF_GROUPS)['中证1000'])
 def leg(self,a,dates='20261202'):
  return {'t':['0930','0931'],'p':[1,1.1],'a':a,'pre':1,'amt':sum(a),'net_buy':None,'date':dates,'interval_minutes':1}
 def test_merge_not_sum_ratios(self):
  legs={'a':self.leg([.7,.9]),'b':self.leg([.4,.5])};old=copy.deepcopy(legs)
  merged=aggregate('g',('a','b'),legs)
  self.assertEqual(merged['a'],[1.1,1.4]);self.assertEqual(merged['amt'],2.5)
  self.assertIsNone(merged['net_buy']);self.assertEqual(legs,old)
  self.assertEqual(merged['p'],legs['a']['p'])
 def test_mixed_dates_missing_times_refused(self):
  legs={'a':self.leg([1,1]),'b':self.leg([1,1],'20261201')}
  with self.assertRaises(ValueError):aggregate('g',('a','b'),legs)
  legs['b']=self.leg([1,1]);legs['b']['t']=['0930','0932']
  with self.assertRaises(ValueError):aggregate('g',('a','b'),legs)
 def test_endpoint_fallback_and_invalid_numeric(self):
  calls=[]
  def fetch(url):
   calls.append(url)
   if 'web.ifzq' in url:raise OSError('501')
   return {'data':{'sz159845':{'data':{'date':'20261202','data':['0930 2 0 100000000','0931 2.1 0 210000000']},'qt':{'sz159845':[0,0,0,'2.1','2',0,0,1,1]}}}}
  leg=fetch_leg(fetch,'sz159845');self.assertEqual(leg['a'],[1,1.1]);self.assertEqual(len(calls),2)
 def test_new_data_consistent(self):
  d=json.loads((ROOT/'data/live.json').read_text());self.assertEqual(d['group_version'],VERSION)
  for name,cs in ETF_GROUPS:
   r=d['etfs'][cs[0]];self.assertEqual(r['members'],list(cs));self.assertEqual(r['t'],sorted(set(r['t'])))
   self.assertAlmostEqual(sum(r['a']),r['amt'],3)
   self.assertTrue(all(x>=0 for x in r['a']))
  b=json.loads((ROOT/'preview-data/turnover-baseline.json').read_text());self.assertEqual(b['group_version'],VERSION)
  for _,cs in ETF_GROUPS:self.assertEqual(b['codes'][cs[0]]['members'],list(cs));self.assertEqual(b['codes'][cs[0]]['sample_days'],20)
 def test_all_historical_daily_sums_and_no_5m_large_stat(self):
  h=json.loads((ROOT/'data/history.json').read_text())
  for d,r in h.items():
   if r.get('总成交额') is not None:self.assertAlmostEqual(sum(r['各组成交额'].values()),r['总成交额'],3)
  for path in (ROOT/'data/minutes').glob('*.json'):
   p=json.loads(path.read_text())
   if p.get('group_version')!=VERSION:continue
   if not p['etfs']:continue
   for r in p['etfs'].values():
    self.assertEqual(r['interval_minutes'],5);self.assertEqual(r['t'][0],'0935');self.assertEqual(r['t'][-1],'1500')
    self.assertAlmostEqual(sum(r['a']),r['amt'],3)
   self.assertIsNone(h[p['date']]['合计'])
 def test_original_history_preserved(self):
  path=ROOT/'archive/etf-single-v1/data/history.json';self.assertTrue(path.exists())
  before=json.loads(path.read_text());self.assertEqual(len(before),22)
  self.assertGreater(before['2026-12-01']['合计'],0)
 def test_frontend_single_formal_page(self):
  html=(ROOT/'index.html').read_text();self.assertIn('创业板统一包含创业板50',html)
  self.assertNotIn('含创业板50',html.split('<div id="banner">')[0])
  self.assertIn('const est=uiNumber(summaryValue)',html)
  self.assertIn('const o={...LIVE.estimates}',html)
  self.assertNotIn('sinaLeg',html)
  for src in re.findall(r'<script>(.*?)</script>',html,re.S):
   result=subprocess.run(['node','--check','-'],input=src,text=True,capture_output=True)
   self.assertEqual(result.returncode,0,result.stderr)
if __name__=='__main__':unittest.main()
