import copy,datetime as dt,json,subprocess,tempfile,unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
import market_direction as m
import live_runner as runner
ROOT=Path(__file__).resolve().parents[1]
NOW=dt.datetime(2026,12,3,19,0,tzinfo=m.TZ)
def row(code='sh600000',outer=60,inner=40,volume=100,amount=1,date='20261203160000'):
 f=['']*88;f[2]=code[2:];f[6]=str(volume);f[7]=str(outer);f[8]=str(inner);f[30]=date;f[37]=str(amount);return f
class DirectionTests(unittest.TestCase):
 def test_each_stock_before_sum_not_shared_shares(self):
  rows=[{'symbol':'sh600000'},{'symbol':'sz000001'}];q={'sh600000':row(amount=100),'sz000001':row('sz000001',outer=20,inner=80,amount=1)}
  r=m.estimate(rows,q,NOW)
  self.assertAlmostEqual(r['estimated_net_yi'],.00194);self.assertTrue(r['complete']);self.assertEqual(r['covered'],2)
  self.assertFalse(r['is_actual_trade_direction_amount'])
 def test_wrong_date_missing_direction_negative_and_wrong_code(self):
  for f in [row(date='20261202150000'),row(outer=0,inner=0),row(amount=-1),row(volume=10),row('sh600001')]:
   with self.assertRaises(ValueError):m.parse_quote('sh600000',f,NOW)
 def test_partial_never_extrapolated_or_zero(self):
  r=m.estimate([{'symbol':'sh600000'},{'symbol':'sz000001'}],{'sh600000':row(amount=100)},NOW)
  self.assertFalse(r['complete']);self.assertEqual(r['covered'],1);self.assertAlmostEqual(r['estimated_net_yi'],.002)
  self.assertIn('sz000001',r['missing'])
 def test_stale_during_session_rejected_and_zero_needs_independent_confirmation(self):
  with self.assertRaises(ValueError):m.parse_quote('sh600000',row(date='20261203093000'),NOW.replace(hour=10,minute=0))
  f=row(outer=0,inner=0,volume=0,amount=0,date='20261202150000')
  with self.assertRaises(ValueError):m.parse_quote('sh600000',f,NOW)
  r=m.parse_quote('sh600000',f,NOW,{'volume':0,'amount':0});self.assertTrue(r['certified_zero']);self.assertEqual(r['estimated_net_yuan'],0)
 def test_close_does_not_compare_current_quotes_with_partial_market_total(self):
  d=NOW.date().isoformat();doc={'minutes':{d:{'date':d,'complete':False,'amount_yi':90}},'daily':{d:{'amount_yi':100}}}
  with patch('market_turnover.request') as get:
   self.assertIsNone(m.close_reference(doc,NOW.replace(hour=14)));self.assertEqual(m.close_reference(doc,NOW),100);get.assert_not_called()
  doc['daily']={}
  with patch('market_turnover.request',return_value='source'),patch('market_turnover.parse_daily',return_value={}) as parse:
   with self.assertRaisesRegex(ValueError,'not published'):m.close_reference(doc,NOW)
   parse.assert_called_once()
 def test_material_scope_discrepancy_stops_unlabeled_proxy(self):
  with self.assertRaises(ValueError):m.estimate([{'symbol':'sh600000'}],{'sh600000':row(amount=100)},NOW,reference_amount=100)
 def test_catalogue_duplicate_and_non_a_rejected(self):
  for kind in ['duplicate','nonA']:
   def get(url):
    if url==m.COUNT_URL:return '4000'
    page=int(url.rsplit('=',1)[1]);codes=['sh'+str(600000+(page-1)*100+i) for i in range(100)]
    if kind=='duplicate':codes[1]=codes[0]
    else:codes[0]='sh510300'
    return json.dumps([{'symbol':c} for c in codes])
   with self.assertRaises(ValueError):m.catalogue(get)
 def test_real_saved_inputs_independently_recompute_and_dates(self):
  d=json.loads((ROOT/'data/market_direction.json').read_text());m.validate(d);r=d['days'][d['latest']];s=Decimal(0);a=Decimal(0)
  self.assertEqual(r['covered'],r['expected']);self.assertEqual(r['expected'],5582)
  for code,x in r['inputs'].items():
   a+=Decimal(str(x['amount_yuan']));o,i=Decimal(str(x['outer'])),Decimal(str(x['inner']));s+=Decimal(str(x['amount_yuan']))*(o-i)/(o+i) if o+i else 0
   if not x['certified_zero']:self.assertTrue(x['source_time'].startswith(r['date']))
  self.assertLess(abs(s/Decimal(10**8)-Decimal(str(r['estimated_net_yi']))),Decimal('.000001'))
  self.assertLess(abs(a/Decimal(10**8)-Decimal(str(r['covered_amount_yi']))),Decimal('.000001'))
 def test_direction_source_failure_does_not_block_unchanged_etf(self):
  from tests.test_live_runner import payload,at
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'data').mkdir();(root/'data/live.json').write_text(json.dumps(payload()))
   with patch.object(runner,'ROOT',root),patch.object(runner,'sync_main'),patch.object(runner,'git') as git:
    out=runner.publish_once(clock=lambda:at(10,0),collect=payload,direction_collect=lambda:(_ for _ in ()).throw(ValueError('failed')))
    self.assertEqual(out,'no meaningful change');git.assert_not_called()
 def test_direction_publishes_alone_in_same_writer(self):
  from tests.test_live_runner import payload,at
  d=json.loads((ROOT/'data/market_direction.json').read_text())
  with tempfile.TemporaryDirectory() as p:
   root=Path(p);(root/'data').mkdir();(root/'data/live.json').write_text(json.dumps(payload()));(root/'data/market_direction.json').write_text(json.dumps(m.empty()))
   with patch.object(runner,'ROOT',root),patch.object(runner,'sync_main'),patch.object(runner,'git') as git,patch('futures_pages_sync.main',return_value=0):
    runner.publish_once(clock=lambda:at(10,0),collect=payload,direction_collect=lambda:d)
    self.assertEqual(git.call_args_list[0].args,('add','--','data/market_direction.json',m.SUMMARY_PATH))
    self.assertEqual(json.loads((root/m.SUMMARY_PATH).read_bytes()),m.display_summary(d))
    git.reset_mock()
    self.assertEqual(runner.publish_once(clock=lambda:at(10,0),collect=payload,direction_collect=lambda:d),'no meaningful change')
    git.assert_not_called()
    # A missing summary is repaired without modifying the complete archive.
    (root/m.SUMMARY_PATH).unlink()
    original=(root/'data/market_direction.json').read_bytes()
    runner.publish_once(clock=lambda:at(10,0),collect=payload,direction_collect=lambda:d)
    self.assertEqual(git.call_args_list[0].args,('add','--',m.SUMMARY_PATH))
    self.assertEqual((root/'data/market_direction.json').read_bytes(),original)
 def test_published_summary_matches_every_visible_field(self):
  d=json.loads((ROOT/'data/market_direction.json').read_bytes());s=json.loads((ROOT/m.SUMMARY_PATH).read_bytes())
  self.assertEqual(s,m.display_summary(d));self.assertLess((ROOT/m.SUMMARY_PATH).stat().st_size,100_000)
  for day,row in s['days'].items():
   self.assertEqual(set(row),{'date','reference_time','phase','estimated_net_yi','covered','expected','complete'})
   for k,v in row.items():self.assertEqual(v,d['days'][day][k])
 def test_selected_overview_footnotes_removed_from_display_only(self):
  s=(ROOT/'index.html').read_text()
  self.assertIn(':is(#k1f,#kCf,#kBf,#marketAmountInfo,#marketNetInfo,#marketRatioInfo){display:none}',s)
  self.assertIn('.overview-group>.kpis>.kpi{min-height:0;height:auto}',s)
  self.assertIn('id="kBf"',s);self.assertIn('id="marketRatioInfo"',s)
  self.assertRegex((ROOT/'dashboard.html').read_text(),r"'index\.html':'[A-Za-z0-9_-]+'")
 def test_frontend_history_not_borrow_latest_and_approximation_label(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('function drawDirection('):s.index('function marketSelection(')]
  js="const assert=require('assert'),els={},document={getElementById:k=>els[k]||(els[k]={})};let view='live',directionLoadFailed=false,DIRECTION_HISTORY=null;const uiNumber=v=>v==null?null:+v;const DIRECTION={latest:'2026-12-03',days:{'2026-12-03':{estimated_net_yi:-511.94,complete:true,reference_time:'2026-12-03T15:00:00+08:00',covered:5582,expected:5582}}};"
  js+=code+"drawDirection();assert(els.marketNet.innerHTML.includes('-511.9'));view='2026-12-02';drawDirection(view);assert.equal(els.marketNet.innerHTML,'暂无数据');assert(!els.marketNetInfo.textContent.includes('12-03'));"
  r=subprocess.run(['node','-'],input=js,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stderr)
  self.assertIn('主动净买入（估算）',s);self.assertIn('loadDirection(requestView).then(renderDirection)',s)
if __name__=='__main__':unittest.main()
