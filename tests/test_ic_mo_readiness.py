import copy
import csv
import datetime as dt
import io
import json
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import Mock, patch

import ic_mo_update as u

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ['合约代码','今开盘','最高价','最低价','成交量','成交金额','持仓量','持仓变化','今收盘','今结算','前结算','涨跌1','涨跌2','Delta']


def csv_bytes(bom=False, spaces=False, missing_close=False):
 out=io.StringIO();w=csv.writer(out)
 w.writerow([' '+v+' ' if spaces else v for v in COLUMNS])
 for code in ['IC2612','IC2701','IC2703','IC2706','MO2612-P-6200']:
  p=200 if code.startswith('MO') else 6000
  w.writerow([code,p,p,p,1000,0,200,0,'null' if missing_close else p,p,p,0,0,-.4 if code.startswith('MO') else '--'])
 return out.getvalue().encode('utf-8-sig' if bom else 'gb18030')


class OfficialReadiness(unittest.TestCase):
 def setUp(self):
  self.url=u.CSV_URL.format(ym='202612',dd='01',ymd='20261201')
  self.args=(self.url,'2026-12-01',6300,6000,7000)

 def test_good_csv(self):
  get=Mock(return_value=csv_bytes());sleep=Mock()
  with redirect_stderr(io.StringIO()) as log:raw,snap,meta=u.fetch_official_snapshot(*self.args,get=get,sleep=sleep)
  self.assertEqual(len(snap['futures']),4);self.assertEqual(len(snap['options']),1)
  self.assertEqual(snap['delta_kind'],'official');sleep.assert_not_called();get.assert_called_once_with(self.url)
  self.assertEqual(meta['attempt'],1);self.assertIn('official_csv_ready',log.getvalue())

 def test_gateway_then_csv_retries_only_source(self):
  get=Mock(side_effect=[b'<html>not ready</html>',csv_bytes()]);sleep=Mock();log=io.StringIO()
  with redirect_stderr(log):_,snap,meta=u.fetch_official_snapshot(*self.args,get=get,sleep=sleep)
  self.assertEqual(get.call_count,2);sleep.assert_called_once_with(30);self.assertEqual(meta['attempt'],2)
  self.assertIn('html',log.getvalue());self.assertIn('header_preview',log.getvalue());self.assertIn(self.url,log.getvalue())

 def test_404_then_ready_and_502_then_ready(self):
  for status in (404,502):
   get=Mock(side_effect=[urllib.error.HTTPError(self.url,status,'temporary',{},None),csv_bytes()]);sleep=Mock()
   with redirect_stderr(io.StringIO()):u.fetch_official_snapshot(*self.args,get=get,sleep=sleep)
   self.assertEqual(get.call_count,2);sleep.assert_called_once_with(30)

 def test_403_does_not_retry(self):
  get=Mock(side_effect=urllib.error.HTTPError(self.url,403,'Forbidden',{},None));sleep=Mock()
  with redirect_stderr(io.StringIO()),self.assertRaisesRegex(ValueError,'第 1 次'):u.fetch_official_snapshot(*self.args,get=get,sleep=sleep)
  get.assert_called_once();sleep.assert_not_called()

 def test_retries_at_most_once(self):
  for raw in (b'',b'<html>404 Not Found</html>',b'bad,columns\n1,2\n'):
   get=Mock(return_value=raw);sleep=Mock()
   with redirect_stderr(io.StringIO()),self.assertRaisesRegex(ValueError,'第 2 次'):u.fetch_official_snapshot(*self.args,get=get,sleep=sleep)
   self.assertEqual(get.call_count,2);sleep.assert_called_once()

 def test_network_timeout_retries_once(self):
  get=Mock(side_effect=TimeoutError('read timed out'));sleep=Mock()
  with redirect_stderr(io.StringIO()),self.assertRaisesRegex(ValueError,'read timed out'):u.fetch_official_snapshot(*self.args,get=get,sleep=sleep)
  self.assertEqual(get.call_count,2);sleep.assert_called_once()

 def test_bom_spaces_supported(self):
  for bom,spaces in [(True,False),(False,True),(True,True)]:
   snap=u.csv_snapshot(csv_bytes(bom=bom,spaces=spaces),'2026-12-01',6300,6000,7000)
   self.assertEqual(snap['futures']['IC2612']['close'],6000)

 def test_valid_header_but_bad_prices_not_retried(self):
  get=Mock(return_value=csv_bytes(missing_close=True));sleep=Mock()
  with redirect_stderr(io.StringIO()),self.assertRaisesRegex(ValueError,'数据校验失败'):u.fetch_official_snapshot(*self.args,get=get,sleep=sleep)
  get.assert_called_once();sleep.assert_not_called()

 def test_metadata_preserved(self):
  details={'url':self.url,'status':200,'content_type':'text/csv','last_modified':'Tue, 01 Dec 2026 08:24:01 GMT'}
  with patch.object(u,'official_response',return_value=(csv_bytes(),details)),redirect_stderr(io.StringIO()):_,_,meta=u.fetch_official_snapshot(*self.args,sleep=Mock())
  for k,v in details.items():self.assertEqual(meta[k],v)
  self.assertIn('sha256',meta);self.assertIn('collected_at',meta)

 def test_close_failure_keeps_packet_and_waits_for_next_scheduled_run(self):
  packet=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());day=u.next_session(dt.date.fromisoformat(packet['state']['date']))
  now=dt.datetime.combine(day,dt.time(17),tzinfo=u.TZ);ds=day.isoformat()
  ix=[{'day':z['date'],'close':z['close']} for z in packet['index_history']]+[{'day':ds,'close':6300}]
  raw=('x('+json.dumps(ix)+');').encode();calls={}
  def get(url):
   calls[url]=calls.get(url,0)+1
   return b'<html>not yet published</html>' if url.endswith('.csv') else raw
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);(root/'data').mkdir();target=root/'data/ic_mo_strategy.json';before=json.dumps(packet).encode();target.write_bytes(before)
   with patch.object(u.time,'sleep') as sleep,redirect_stderr(io.StringIO()),self.assertRaisesRegex(ValueError,'未就绪'):u.run(root,'close',now=now,get=get)
   self.assertEqual(target.read_bytes(),before);self.assertEqual(calls[u.legacy.INDEX_URL],1);self.assertEqual(calls[u.INDEX1000],1)
   self.assertEqual([v for k,v in calls.items() if k.endswith('.csv')],[1]);sleep.assert_not_called()

 def test_already_current_no_fetch(self):
  packet=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());now=dt.datetime.combine(dt.date.fromisoformat(packet['state']['date']),dt.time(17),tzinfo=u.TZ)
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);(root/'data').mkdir();target=root/'data/ic_mo_strategy.json';before=json.dumps(packet).encode();target.write_bytes(before);get=Mock(side_effect=AssertionError('must not fetch'))
   self.assertEqual(u.run(root,'close',now=now,get=get)['state'],'already_current');self.assertEqual(target.read_bytes(),before);get.assert_not_called()

class CloseLedger(unittest.TestCase):
 def test_same_close_roll_persists_once_without_preview(self):
  import copy
  from ic_mo_coordinator import ready
  from ic_mo_history import append_live
  p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());sim=p['simulation']
  anchor=sim['reviewed_date'];day=u.next_session(dt.date.fromisoformat(anchor)).isoformat()
  q=copy.deepcopy(p['close']['snapshot']);q.update(date=day,asof=day+'T15:00:00+08:00',delta_kind='official'); old=next(iter(sim['state']['futures'])); new=max(k for k,v in q['futures'].items() if k!=old and v['days']>=12)
  self.assertIn(old,q['futures']);self.assertNotEqual(old,new)
  q['index500']=6500.;q['ma250']=7800.
  for k,v in q['futures'].items():v.update(close=6500.,settle=6500.)
  q['futures'][new].update(close=6000.,settle=6000.)
  q['atm_iv']={'value':.40,'kind':'settle'}
  prior=copy.deepcopy(p['history_live']); was_enabled=sim.get('accounting')==u.simulation.CLOSE_LEDGER
  self.assertEqual(u.simulation.enable_close_ledger(p),not was_enabled)
  # A separate preview can propose a roll without touching holdings, costs, events or history.
  before=copy.deepcopy(sim); intraday=copy.deepcopy(q);intraday.update(asof=day+'T14:43:00+08:00',delta_kind='implied-intraday',sources=[{'collected_at':day+'T14:44:00+08:00'}]);
  self.assertTrue(u.simulation.save_preview(p,intraday,u.holdings,day+'T14:44:00+08:00',u.fee_variant(day)))
  self.assertTrue(ready(p,'preview',day));self.assertEqual(sim,before | {'preview_saved':day})
  # The close path must also work when there was no usable preview.
  sim.pop('preview_saved');p['preview']=None
  self.assertTrue(u.simulation.book_close(p,q,u.holdings,day+'T16:30:00+08:00',u.fee_variant(day))); p['latest']=day;append_live(p,q)
  r=p['close'];self.assertTrue(ready(p,'close',day));self.assertFalse(r['review']['preview_available']);self.assertIsNone(sim['pending']);self.assertEqual(sim['state']['futures'],{new:r['ic_lots']});self.assertGreater(r['ic_lots'],0)
  self.assertEqual([(t['code'],t['price'],t['phase']) for t in r['trades'] if t['asset']=='future'],[(old,6500.,'close_execution'),(new,6000.,'close_execution')]);self.assertEqual(r['post_close_holdings']['ic'][0]['average'],6000.)
  self.assertEqual(p['history_live'][:-1],prior);self.assertEqual(p['history_live'][-1]['trades'],r['trades']); self.assertEqual(p['history_live'][-1]['equity'],sim['state']['equity'])
  saved=copy.deepcopy(p);self.assertFalse(u.simulation.book_close(p,q,u.holdings,day+'T17:00:00+08:00',u.fee_variant(day)));append_live(p,q);self.assertEqual(p,saved)
  sim['holdings']=None
  with self.assertRaisesRegex(ValueError,'同批模拟仓不一致'):ready(p,'close',day)

if __name__=='__main__':unittest.main()
