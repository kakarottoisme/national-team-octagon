"""Offline same-code fallback and independent event recovery regression."""
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import etf_share_flows as f
import ic_mo_update as u
import dashboard_watchdog as w
ROOT=Path(__file__).resolve().parents[1]
class SourceRecovery(unittest.TestCase):
 def responses(self,code='588000',amount='1400',volume='1000',check_volume='1001',close='1.4'):
  native='quotebridge_v6_line_hs_'+code+'_01_last('+json.dumps({'data':f'20261221,1.4,1.5,1.3,{close},{volume},{amount}'})+')'
  checked=json.dumps([{'day':'2026-12-21','open':'1.4','high':'1.5','low':'1.3','close':'1.4','volume':check_volume}])
  return lambda url,**kw:(200,native if '10jqka' in url else checked)
 def test_native_amount_crosschecks_independent_prices_volume_and_units(self):
  d=dt.date(2026,12,21);q=f.fetch_verified_history_quotes('588000',d,d,self.responses())[d.isoformat()]
  self.assertEqual(q['volume_hand'],'10');self.assertEqual(q['amount_yuan'],'1400');self.assertIn('verification_sha256',q)
  for opts in [{'amount':'140000'},{'check_volume':'2000'},{'close':'1.45'}]:
   with self.subTest(opts=opts),self.assertRaises(ValueError):f.fetch_verified_history_quotes('588000',d,d,self.responses(**opts))
 def test_wrong_identity_or_date_never_filled(self):
  d=dt.date(2026,12,21)
  with self.assertRaises(ValueError):f.fetch_verified_history_quotes('588000',d,d,self.responses(code='588080'))
  self.assertEqual(f.fetch_verified_history_quotes('588000',d+dt.timedelta(days=1),d+dt.timedelta(days=1),self.responses()),{})
 def test_history_fallback_only_missing_valid_quotes_retained(self):
  day='2026-12-21';codes=['588000','588080'];h=f.empty_history();h['days'][day]={c:{'stat_date':day,'tot_vol_wan':'1'} for c in codes};h['quotes'][day]={'588080':{'close':'1.4','volume_hand':'10','amount_yuan':'1400','source':'original'}}
  q={'close':'1.4','volume_hand':'10','amount_yuan':'1400','source':'verified'}
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);p=r/'h.json';p.write_text(json.dumps(h))
   with patch.object(f,'BY_CODE',{c:f.BY_CODE[c] for c in codes}),patch.object(f,'HISTORY_PATH',p),patch.object(f,'FLOWS_PATH',r/'f.json'),patch.object(f,'SZSE_PATH',r/'s.json'),patch.object(f,'fetch_kline',return_value={}),patch.object(f,'fetch_tencent_close',side_effect=ValueError('no current')),patch.object(f,'fetch_verified_history_quotes',return_value={day:q}) as fallback,patch.object(f,'fetch_sse',return_value=(0,{})),patch.object(f,'pull_szse_dated',return_value=({},[])),patch.object(f,'build_flows',return_value={'as_of':day}):
    f.update_recent(now=dt.datetime(2026,12,22,18,tzinfo=u.TZ),sleep=lambda _:None)
   self.assertEqual(fallback.call_count,1);self.assertEqual(fallback.call_args.args[0],'588000');saved=json.loads(p.read_bytes());self.assertEqual(saved['quotes'][day]['588080'],h['quotes'][day]['588080'])
 def test_independent_event_does_not_relabel_expired_preview(self):
  for h,m,mode in [(14,30,'preview'),(14,59,'preview'),(15,0,None),(16,29,None),(16,30,'close'),(23,0,'close')]:
   self.assertEqual(u.event_recovery_mode(dt.datetime(2026,12,22,h,m,tzinfo=u.TZ)),mode)
  self.assertEqual(u.workflow_mode('',u.PREVIEW_SCHEDULE,dt.datetime(2026,12,22,18,tzinfo=u.TZ)),'preview')
  text=(ROOT/'.github/workflows/ic-mo-signal.yml').read_text();self.assertIn('workflow_run:',text);self.assertIn('head_repository.full_name',text);self.assertNotIn('workflows: [Refresh IC MO current signal',text)
 def test_late_watchdog_has_close_target_and_previous_ratio_day(self):
  now=dt.datetime(2026,12,22,17,26,tzinfo=u.TZ);targets=w.due('intraday',now)
  self.assertEqual(targets['combo'],'2026-12-22');self.assertEqual(targets['collateral'],'2026-12-21')
if __name__=='__main__':unittest.main()
