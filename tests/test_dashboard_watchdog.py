import datetime as dt,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import dashboard_watchdog as w
class WatchdogTests(unittest.TestCase):
 def now(self,h,m,day=27):return dt.datetime(2026,11,day,h,m,tzinfo=w.TZ)
 def test_node_windows_and_daily_last_session(self):
  self.assertEqual(set(w.due('intraday',self.now(9,20))),{'live'})
  self.assertEqual(w.due('intraday',self.now(12,5)),{})
  self.assertEqual(set(w.due('intraday',self.now(16,10))),{'futures','ic'})
  self.assertEqual(set(w.due('intraday',self.now(17,20))),{'futures','ic','cycle'})
  self.assertEqual(w.due('daily',self.now(0,40,28))['archive'],'2026-11-27')
  self.assertEqual(w.due('daily',self.now(0,40,29)),{})
 def test_workflow_dedupe_and_reserve_before_dispatch(self):
  state={'attempts':{}};saved=[];calls=[]
  def gh(*a):
   self.assertEqual(next(iter(state['attempts'].values())),'reserved');calls.append(a);return ''
  with patch.object(w,'active',return_value=False),patch.object(w,'gh',gh):
   a=w.repair('futures',state,'2026-11-27-16-20-futures',lambda s:saved.append(1))
   b=w.repair('global',state,'2026-11-27-16-20-global',lambda s:saved.append(1))
  self.assertEqual(len(calls),1);self.assertIn('already',b)
 def test_busy_does_not_dispatch(self):
  with patch.object(w,'active',return_value=True),patch.object(w,'gh') as g:
   w.repair('ic',{'attempts':{}},'node',lambda _:None);g.assert_not_called()
 def test_unknown_dispatch_outcome_not_retried(self):
  state={'attempts':{}}
  with patch.object(w,'active',return_value=False),patch.object(w,'gh',side_effect=RuntimeError('unconfirmed')):
   with self.assertRaises(RuntimeError):w.repair('ic',state,'node-ic',lambda _:None)
  self.assertEqual(next(iter(state['attempts'].values())),'reserved')
  with patch.object(w,'active',return_value=False),patch.object(w,'gh') as g:w.repair('ic',state,'node-ic',lambda _:None);g.assert_not_called()
 def test_old_values_not_changed_when_complete(self):
  state={'attempts':{}}
  with patch('ashare_tasks.margin_missing',return_value=[]),patch.object(w,'verify_publication') as verify,patch.object(w,'load',return_value={}),patch('ashare_tasks.build_margin_update') as build:
   w.repair('margin',state,'test-margin',lambda _:None,'2026-11-26');build.assert_not_called();verify.assert_called_once()
 def test_uncertain_dispatch_blocks_future_node(self):
  state={'attempts':{'yesterday-ic-strategy.yml':'reserved'}}
  with patch.object(w,'active',return_value=False),patch.object(w,'gh') as g:
   out=w.repair('ic',state,'today-ic',lambda _:None);g.assert_not_called();self.assertIn('unconfirmed',out)
 def test_all_active_states_server_filter(self):
  calls=[]
  def gh(*a):
   calls.append(a)
   return json.dumps({'total_count':1 if 'status=pending' in a else 0})
  with patch.object(w,'gh',gh):self.assertTrue(w.active('live.yml'))
  self.assertEqual(len(calls),4);self.assertTrue(all('per_page=1' in a for a in calls))
 def test_complete_archive_never_overwritten(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'data/minutes').mkdir(parents=True);(root/'data/minutes/2026-11-27.json').touch()
   (root/'data/minutes/2026-11-27.json').write_text('{}')
   with patch.object(w,'ROOT',root),patch.object(w,'load',return_value={'2026-11-27':{}}),patch('archive.validate_complete'),patch('restore_archive_snapshot.latest_revision',return_value=None),patch.object(w,'verify_publication') as verify,patch('restore_archive_snapshot.from_git') as recovery:
    w.repair('archive',{'attempts':{}},'a',lambda _:None,'2026-11-27');recovery.assert_not_called();verify.assert_called_once()
 def test_dispatch_stays_unresolved_until_rechecked(self):
  state={'attempts':{},'unresolved':{}}
  with patch.object(w,'due',return_value={'ic':'2026-11-27'}),patch.object(w,'assess',return_value=['missing']),patch.object(w,'repair',return_value='existing workflow dispatched'):
   w.inspect('intraday',state,lambda _:None)
  self.assertIn('ic',state['unresolved'])
  with patch.object(w,'due',return_value={'ic':'2026-11-27'}),patch.object(w,'assess',return_value=[]):w.inspect('intraday',state,lambda _:None)
  self.assertNotIn('ic',state['unresolved'])
 def test_market_read_is_part_of_same_live_watchdog(self):
  self.assertEqual(w.MODULES['live'],('live.yml',['data/live.json','data/market_turnover.json','data/market_direction.json']))
  self.assertIn('market',w.due('daily',self.now(0,40,28)))
 def test_no_sync_or_assessment_when_no_targets(self):
  state={'attempts':{},'unresolved':{}}
  with patch.object(w,'due',return_value={}),patch.object(w,'sync_checkout') as sync,patch.object(w,'assess') as assess:
   self.assertEqual(w.run_inspection('intraday',state,lambda _:None),{})
   sync.assert_not_called();assess.assert_not_called()
 def test_replans_after_sync_without_inspecting_expired_target(self):
  state={'attempts':{},'unresolved':{}}
  with patch.object(w,'due',side_effect=[{'live':'2026-11-27'},{}]),patch.object(w,'sync_checkout') as sync,patch.object(w,'assess') as assess:
   self.assertEqual(w.run_inspection('intraday',state,lambda _:None),{})
   sync.assert_called_once();assess.assert_not_called()
 def test_followup_does_not_repeat_healthy_late_check_or_holiday(self):
  healthy={'ic':{'problems':[]}}
  pending={'ic':{'problems':['missing']}}
  self.assertIsNone(w.next_followup('intraday',self.now(20,20),healthy))
  self.assertEqual(w.next_followup('intraday',self.now(20,20),pending),self.now(20,35))
  self.assertIsNone(w.next_followup('intraday',self.now(20,20),pending,True))
  self.assertEqual(w.next_followup('intraday',self.now(9,20),healthy),self.now(9,25))
  self.assertEqual(w.next_followup('intraday',self.now(15,40),healthy),self.now(15,50))
  self.assertIsNone(w.next_followup('intraday',self.now(9,20,28),{}))
 def test_daily_skips_weekend_and_unknown_calendar(self):
  self.assertEqual(w.due('daily',dt.datetime(2026,11,30,0,40,tzinfo=w.TZ)),{})
  with patch.object(w,'is_trading_day',side_effect=ValueError('unknown')):
   with self.assertRaises(ValueError):w.due('daily',self.now(0,40,28))
 def test_collateral_night_checks_only_due_disclosure_day(self):
  self.assertEqual(w.due('daily',self.now(0,40,28))['collateral'],'2026-11-26')
  self.assertNotIn('collateral',w.due('intraday',self.now(15,40)))
  self.assertEqual(w.due('daily',self.now(0,40,29)),{})
 def test_collateral_checks_business_date_and_published_packet(self):
  from margin_collateral import SCHEMA
  k='2026-11-26'; p={'schema':SCHEMA,'days':{}}; now=self.now(0,40,28)
  with patch.object(w,'load',return_value=p):
   self.assertEqual(w.assess('collateral',k,now,lambda _:p),['official maintenance ratio missing '+k])
   row={'schema':SCHEMA,'days':{k:{'pct':252.298,'source':'https://www.csdata.cn/cmsmc/sample.xlsx'}}}
   self.assertTrue(any('Pages differs' in reason for reason in w.assess('collateral',k,now,lambda _:row)))
   with patch.object(w,'load',return_value=row):self.assertEqual(w.assess('collateral',k,now,lambda _:row),[])
 def test_collateral_late_source_only_writes_ratio_and_rechecks_publication(self):
  from margin_collateral import PATH
  key='2026-11-26-daily-collateral'; target='2026-11-26'; state={'attempts':{}}
  with patch('margin_collateral.load_records',return_value={}),patch('margin_collateral.update',return_value=(True,True,[])) as update,patch('ashare_tasks.commit_files') as push,patch.object(w,'verify_publication') as verify:
   self.assertEqual(w.repair('collateral',state,key,lambda _:None,target),'scoped append-only repair completed')
   update.assert_called_once_with(w.ROOT,target,pages=2,required_days=[target]);push.assert_called_once_with([PATH],'watchdog margin collateral '+target);verify.assert_called_once_with([PATH]);self.assertEqual(state['attempts'][key],'completed')
 def test_collateral_unavailable_does_not_reserve_unknown_write(self):
  key='2026-11-26-daily-collateral';state={'attempts':{}}
  with patch('margin_collateral.load_records',return_value={}),patch('margin_collateral.update',return_value=(False,False,['2026-11-26'])) as update,patch('ashare_tasks.commit_files') as push:
   self.assertIn('not yet available',w.repair('collateral',state,key,lambda _:None,'2026-11-26'))
   self.assertEqual(state['attempts'][key],'unavailable');push.assert_not_called()
   self.assertIn('already attempted',w.repair('collateral',state,key,lambda _:None,'2026-11-26'));update.assert_called_once()
if __name__=='__main__':unittest.main()
