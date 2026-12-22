"""Offline stability tests: no market collection, dispatch or production mutation."""
import datetime as dt
import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
import dashboard_watchdog as w
import ic_mo_coordinator as c
import live_runner as l

class StabilityRecovery(unittest.TestCase):
    def test_incident_repeated_checks_close_only_after_verification(self):
        state={};now=dt.datetime(2026,12,22,17,20,tzinfo=w.TZ)
        bad={'combo':{'target':'2026-12-22','problems':['missing'],'action':'writer_requested'}}
        w.record_incidents(state,bad,now);w.record_incidents(state,bad,now+dt.timedelta(minutes=10))
        item=state['incidents']['combo|2026-12-22']
        self.assertEqual(len(state['incidents']),1);self.assertEqual(item['checks'],2);self.assertEqual(item['state'],'unresolved')
        self.assertNotIn('resolved_at',item)
        good={'combo':{'target':'2026-12-22','problems':[],'action':'no repair'}}
        w.record_incidents(state,good,now+dt.timedelta(minutes=20))
        self.assertEqual(item['state'],'resolved');self.assertEqual(item['first_seen'],now.isoformat())
        w.record_incidents(state,{'combo':{'target':'2026-12-23','error':'TimeoutError'}},now+dt.timedelta(days=1))
        self.assertEqual(len(state['incidents']),2)

    def test_standalone_coordinator_refreshes_before_read(self):
        with tempfile.TemporaryDirectory() as t:
            order=[]
            def sync(root):order.append('sync');return {'checkout_before':'old','checkout_after':'new'}
            def coordinate(*a,**kw):order.append('read');return {'state':'ready','notify':False}
            with patch.object(c,'sync_coordinator_checkout',side_effect=sync),patch.object(c,'coordinate',side_effect=coordinate):
                result=c.coordinate_locked(t,'close',Path(t)/'state')
            self.assertEqual(order,['sync','read']);self.assertEqual(result['state'],'ready')
            record=json.loads((Path(t)/'state/ic-mo-timing.jsonl').read_text())
            self.assertEqual(record['checkout_after'],'new')

    def test_sync_failure_never_dispatches_or_reads_old_packet(self):
        with tempfile.TemporaryDirectory() as t,patch.object(c,'sync_coordinator_checkout',side_effect=ValueError('dirty')),patch.object(c,'coordinate') as work:
            result=c.coordinate_locked(t,'close',Path(t)/'state')
            self.assertEqual(result['state'],'unresolved');work.assert_not_called()

    def test_watchdog_does_not_duplicate_checkout_sync(self):
        with tempfile.TemporaryDirectory() as t,patch.object(c,'sync_coordinator_checkout') as sync,patch.object(c,'coordinate',return_value={'state':'ready','notify':False}):
            c.coordinate_locked(t,'close',Path(t)/'state',origin='intraday_close_watchdog')
            sync.assert_not_called()

    def test_dirty_checkout_refuses_fetch(self):
        import subprocess
        calls=[]
        def run(args,**kw):
            calls.append(args);return subprocess.CompletedProcess(args,0,stdout=' M data/ic_mo_strategy.json',stderr='')
        with patch.object(c.subprocess,'run',side_effect=run):
            with self.assertRaisesRegex(ValueError,'unpublished'):c.sync_coordinator_checkout('/unused')
        self.assertEqual(len(calls),1)

    def test_confirmed_push_pages_failure_recovers_without_recollection(self):
        now=dt.datetime(2026,12,22,10,0,tzinfo=l.TZ);end=now+dt.timedelta(minutes=6)
        class Clock:
            @classmethod
            def now(cls,tz):return cls.value
        Clock.value=now
        def sleep(seconds):Clock.value+=dt.timedelta(seconds=seconds)
        pending=l.PublicationPending(['data/live.json'])
        output=io.StringIO()
        with patch.object(l.dt,'datetime',Clock),patch.object(l,'session_end',return_value=end),patch.object(l,'market_close_window',return_value=False),patch.object(l,'publish_once',side_effect=[pending,'no meaningful change']) as collect,patch.object(l,'sync_main') as sync,patch('futures_pages_sync.main',return_value=0) as verify,patch.object(l.time,'sleep',side_effect=sleep),patch('sys.argv',['live_runner.py']),redirect_stdout(output):
            self.assertEqual(l.main(),0)
        self.assertEqual(collect.call_count,2);sync.assert_called_once();verify.assert_called_once_with(['data/live.json','--timeout','120'])
        self.assertIn('publication recovered',output.getvalue())

    def test_unknown_push_still_stops_no_replay(self):
        now=dt.datetime(2026,12,22,10,0,tzinfo=l.TZ)
        class Clock:
            @classmethod
            def now(cls,tz):return now
        with patch.object(l.dt,'datetime',Clock),patch.object(l,'session_end',return_value=now+dt.timedelta(minutes=6)),patch.object(l,'market_close_window',return_value=False),patch.object(l,'publish_once',side_effect=l.PublishError('unknown push')) as collect,patch('futures_pages_sync.main') as verify,patch('sys.argv',['live_runner.py']),redirect_stdout(io.StringIO()):
            self.assertEqual(l.main(),1)
        collect.assert_called_once();verify.assert_not_called()

if __name__=='__main__':unittest.main()
