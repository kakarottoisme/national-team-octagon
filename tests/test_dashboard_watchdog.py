import datetime as dt,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import dashboard_watchdog as w
class WatchdogTests(unittest.TestCase):
 def now(self,h,m,day=27):return dt.datetime(2026,11,day,h,m,tzinfo=w.TZ)
 def test_node_windows_and_daily_last_session(self):
  self.assertEqual(set(w.due('intraday',self.now(9,20))),{'live'})
  self.assertEqual(w.due('intraday',self.now(12,5)),{})
  self.assertEqual(set(w.due('intraday',self.now(16,10))),{'futures','ic','combo','collateral'})
  self.assertEqual(set(w.due('intraday',self.now(17,20))),{'futures','ic','combo','cycle','collateral'})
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
 def test_close_watchdog_reuses_coordinator_after_1720_and_retains_gap(self):
  s={'attempts':{},'unresolved':{}};d='2026-11-27'
  with patch.object(w,'coordinate_locked',return_value={'state':'writer_requested','notify':False}) as coord,patch.object(w,'assess',return_value=['IC+MO close not ready '+d]),patch.object(w,'repair') as repair,patch.object(w,'verify_publication') as pages:
   result=w.inspect('intraday',s,lambda _:None,now=self.now(17,20),plan=({'combo':d},False),state_dir=Path('/unused'))
   coord.assert_called_once_with(w.ROOT,'close',Path('/unused'),origin='intraday_close_watchdog')
   self.assertEqual(result['combo']['action'],'writer_requested');self.assertIn('combo',s['unresolved']);repair.assert_not_called();pages.assert_not_called()
 def test_close_watchdog_ready_rechecks_both_stages(self):
  s={'attempts':{},'unresolved':{}};d='2026-11-27'
  with patch.object(w,'coordinate_locked',return_value={'state':'ready','notify':False}),patch.object(w,'assess',side_effect=[['IC+MO close not ready '+d],[]]):
   result=w.inspect('intraday',s,lambda _:None,now=self.now(17,20),plan=({'combo':d},False),state_dir=Path('/unused'))
   self.assertFalse(result['combo']['problems']);self.assertNotIn('combo',s['unresolved'])
 def test_close_watchdog_not_before_cutoff_or_check_only_or_daily(self):
  s={'attempts':{},'unresolved':{}};d='2026-11-27'
  with patch.object(w,'coordinate_locked') as coord,patch.object(w,'assess',return_value=['IC+MO close not ready '+d]),patch.object(w,'repair',return_value='observe only'):
   for mode,now,check,verify,day in [('intraday',self.now(17,10),False,False,d),('intraday',self.now(17,20),True,False,d),('intraday',self.now(17,20),False,True,d),('daily',self.now(0,40,28),False,False,d),('intraday',self.now(17,20),False,False,'2026-11-26')]:
    w.inspect(mode,s,lambda _:None,check_only=check,now=now,plan=({'combo':day},verify),state_dir=Path('/unused'))
   coord.assert_not_called()
 def test_market_read_is_part_of_same_live_watchdog(self):
  self.assertEqual(w.MODULES['live'],('live.yml',['data/live.json','data/market_turnover.json','data/market_direction.json','data/market_direction_summary.json']))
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
  self.assertEqual(w.due('intraday',self.now(15,40))['collateral'],'2026-11-26')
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
 def test_pages_lag_repairs_deployment_only_and_revalidates(self):
  s={'attempts':{},'unresolved':{}};p='data/ic_mo_strategy.json'
  with patch.object(w,'assess',side_effect=[['Pages differs from latest repository: '+p],[]]),patch.object(w,'verify_publication') as publish,patch.object(w,'repair') as write:
   r=w.inspect('daily',s,lambda _:None,now=self.now(0,40,28),plan=({'combo':'2026-11-27'},False))
   publish.assert_called_once_with([p]);write.assert_not_called();self.assertFalse(r['combo']['problems'])
 def test_pages_transport_error_does_not_dispatch_source(self):
  s={'attempts':{},'unresolved':{}}
  with patch.object(w,'assess',side_effect=TimeoutError('read timed out')),patch.object(w,'repair') as write:
   r=w.inspect('daily',s,lambda _:None,now=self.now(0,40,28),plan=({'flows':'2026-11-27'},False));write.assert_not_called();self.assertEqual(r['flows']['error'],'TimeoutError')
 def test_combo_windows_and_non_writer(self):
  d='2026-11-27';p={'marker':'fake'}
  with patch.object(w,'load',return_value=p),patch('ic_mo_coordinator.ready',return_value=False) as ready:
   self.assertEqual(len(w.assess('combo',d,self.now(15,0),lambda _:p)),1);ready.assert_called_once_with(p,'preview',d);ready.reset_mock()
   self.assertEqual(len(w.assess('combo',d,self.now(16,30),lambda _:p)),2);self.assertEqual([a.args[1] for a in ready.call_args_list],['preview','close'])
  with patch.object(w,'gh') as api:
   self.assertIn('never replay',w.repair('combo',{'attempts':{}},'key',lambda _:None,d));api.assert_not_called()
 def test_intraday_combo_fallback_starts_at_1435_and_stays_silent(self):
  s={'attempts':{},'unresolved':{}};d='2026-11-27'
  self.assertEqual(list(w.due('intraday',self.now(14,34))),['live'])
  self.assertEqual(list(w.due('intraday',self.now(14,35))),['combo','live'])
  self.assertEqual(w.next_followup('intraday',self.now(14,35),{},True),self.now(14,40))
  with tempfile.TemporaryDirectory() as tmp,patch.object(w,'coordinate_locked',return_value={'state':'writer_requested','notify':False}) as coord,patch.object(w,'assess',return_value=[]),patch.object(w,'verify_publication') as pages,patch.object(w,'repair') as repair:
   r=w.inspect('intraday',s,lambda _:None,followup=True,now=self.now(14,35),state_dir=Path(tmp))
   coord.assert_called_once_with(w.ROOT,'preview',Path(tmp),origin='intraday_watchdog',refresh=w.sync_checkout)
   self.assertEqual(r['combo']['action'],'writer_requested');self.assertIn('combo',s['unresolved']);pages.assert_not_called();repair.assert_not_called()
   coord.return_value={'state':'publication_pending','notify':False}
   self.assertEqual(w.inspect('intraday',s,lambda _:None,followup=True,now=self.now(14,40),state_dir=Path(tmp))['combo']['action'],'publication_pending')
   pages.assert_not_called();repair.assert_not_called();self.assertFalse(s['attempts'])
   coord.return_value={'state':'ready','notify':False}
   self.assertEqual(w.inspect('intraday',s,lambda _:None,followup=True,now=self.now(14,45),state_dir=Path(tmp))['combo']['problems'],[])
   self.assertNotIn('combo',s['unresolved'])
 def test_no_preview_dispatch_in_daily_close_check_only_or_wrong_day(self):
  s={'attempts':{},'unresolved':{}};d='2026-11-27'
  self.assertNotIn('combo',w.due('intraday',self.now(14,35,28)))
  with patch.object(w,'coordinate_locked') as coord,patch.object(w,'assess',return_value=[]):
   for mode,now,day,check,verify in (
    ('intraday',self.now(14,34),d,False,False),('intraday',self.now(15,0),d,False,False),
    ('intraday',self.now(16,30),d,False,False),('daily',self.now(14,35),d,False,False),
    ('intraday',self.now(14,35),d,True,False),('intraday',self.now(14,35),d,False,True),
    ('intraday',self.now(14,35),'2026-11-26',False,False)):
    w.inspect(mode,s,lambda _:None,check_only=check,now=now,plan=({'combo':day},verify),state_dir=Path('/unused'))
   coord.assert_not_called()
 def test_end_of_preview_window_only_observes_even_when_pages_are_behind(self):
  s={'attempts':{},'unresolved':{}};d='2026-11-27'
  with patch.object(w,'coordinate_locked') as coord,patch.object(w,'assess',return_value=['Pages differs from latest repository: data/ic_mo_strategy.json']),patch.object(w,'verify_publication') as pages,patch.object(w,'repair') as repair:
   for minute in (0,5):
    r=w.inspect('intraday',s,lambda _:None,now=self.now(15,minute),plan=({'combo':d},False),state_dir=Path('/unused'))
    self.assertTrue(r['combo']['problems'])
   coord.assert_not_called();pages.assert_not_called();repair.assert_not_called()
 def test_history_uses_code_not_count_and_same_day_vwap(self):
  import etf_share_flows as f
  d='2026-12-18';a,b=list(f.BY_CODE)[:2];h={'days':{d:{c:{'stat_date':d,'tot_vol_wan':'100'} for c in f.BY_CODE}},'quotes':{d:{c:{'volume_hand':'10','amount_yuan':'20'} for c in f.BY_CODE}}};self.assertEqual(f.coverage_gaps(h,d),([],[]));h['days'][d]['wrong']=h['days'][d].pop(a);h['quotes'][d][b]['volume_hand']='0';self.assertEqual(f.coverage_gaps(h,d),([a],[b]))
 def test_archive_retry_no_snapshot_does_not_reserve_writer(self):
  from restore_archive_snapshot import ArchiveSnapshotUnavailable
  s={'attempts':{}};d='2026-11-27'
  with tempfile.TemporaryDirectory() as t,patch.object(w,'load',return_value={}),patch('restore_archive_snapshot.from_git',side_effect=ArchiveSnapshotUnavailable()),patch('ashare_tasks.commit_files') as commit:
   with patch.object(w,'ROOT',Path(t)):self.assertIn('nothing written',w.repair('archive',s,'target-archive',lambda _:None,d))
   self.assertEqual(s['attempts']['target-archive'],'unavailable');commit.assert_not_called()
if __name__=='__main__':unittest.main()
