"""Offline collection-clock regression; no quotes, dispatch or production writes."""
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import ic_mo_coordinator as c

ROOT = Path(__file__).resolve().parents[1]
DAY = '2026-12-03'

def packet(asof='14:40:00', collected='14:43:00'):
    snap = {'date': DAY, 'asof': DAY+'T'+asof+'+08:00', 'sources': [
        {'url': 'https://hq.sinajs.cn/', 'collected_at': DAY+'T'+collected+'+08:00'}]}
    record = {'snapshot': snap, 'rule_version': 'test-current', 'a': 2, 'b': 0,
              'c': 2, 'd': 0, 'ic_lots': 4, 'ic_target': {'IC2612': 4},
              'mo_target': {'MO2612-P-6300': 4}}
    return {'schema': 'ic-mo-model-1', 'rule_version': 'test-current',
            'preview': record, 'close': copy.deepcopy(record), 'latest': DAY,
            'simulation': {'preview_executed': DAY, 'reviewed_date': DAY}}

class PreviewTiming(unittest.TestCase):
    def test_original_incident_under_original_authorized_window(self):
        p = packet('14:33:00', '14:35:07'); before = copy.deepcopy(p)
        with patch.object(c, 'PREVIEW_START', dt.time(14, 35)), patch.object(c, 'PREVIEW_REFERENCE_START', dt.time(14, 32)):
            self.assertTrue(c.ready(p, 'preview', DAY))
        self.assertEqual(p, before)

    def test_current_window_preserved_and_quote_before_collection_allowed(self):
        self.assertEqual(c.PREVIEW_START, dt.time(14, 43))
        self.assertEqual(c.PREVIEW_REFERENCE_START, dt.time(14, 40))
        self.assertTrue(c.ready(packet(), 'preview', DAY))
        self.assertFalse(c.ready(packet('14:39:59', '14:43:00'), 'preview', DAY))
        with self.assertRaises(ValueError): c.ready(packet('14:42:00', '14:42:59'), 'preview', DAY)

    def test_age_boundaries_preserve_existing_tolerance(self):
        for quote in ('14:41:00', '14:44:10'):
            with self.subTest(quote=quote): self.assertTrue(c.ready(packet(quote, '14:44:00'), 'preview', DAY))
        for quote in ('14:40:59', '14:44:11'):
            with self.subTest(quote=quote), self.assertRaises(ValueError): c.ready(packet(quote, '14:44:00'), 'preview', DAY)

    def test_end_window_boundary(self):
        self.assertTrue(c.ready(packet('14:59:59', '14:59:59'), 'preview', DAY))
        self.assertFalse(c.ready(packet('15:00:00', '15:00:00'), 'preview', DAY))
        with self.assertRaises(ValueError): c.ready(packet('14:59:59', '15:00:00'), 'preview', DAY)

    def test_cross_day_quote_and_collection_rejected(self):
        for field in ('quote', 'collection'):
            p = packet()
            if field == 'quote': p['preview']['snapshot']['asof'] = '2026-12-02T14:40:00+08:00'
            else: p['preview']['snapshot']['sources'][0]['collected_at'] = '2026-12-02T14:43:00+08:00'
            with self.subTest(field=field), self.assertRaises(ValueError): c.ready(p, 'preview', DAY)

    def test_missing_collection_never_falls_back_to_publication(self):
        for sources in (None, [], [{'url': 'https://hq.sinajs.cn/'}]):
            p = packet(); p['preview']['snapshot']['sources'] = sources; p['preview']['published_at'] = DAY+'T14:43:00+08:00'
            with self.subTest(sources=sources), self.assertRaises(ValueError): c.ready(p, 'preview', DAY)

    def test_invalid_or_naive_timestamps_fail_closed(self):
        for field in ('quote', 'collection'):
            for value in ('invalid', None, DAY+'T14:43:00'):
                p = packet()
                if field == 'quote': p['preview']['snapshot']['asof'] = value
                else: p['preview']['snapshot']['sources'][0]['collected_at'] = value
                with self.subTest(field=field, value=value), self.assertRaises((ValueError, TypeError)): c.ready(p, 'preview', DAY)

    def test_offsets_are_normalized(self):
        p = packet(); p['preview']['snapshot']['asof'] = DAY+'T06:40:00+00:00'
        p['preview']['snapshot']['sources'][0]['collected_at'] = DAY+'T06:43:00+00:00'
        self.assertTrue(c.ready(p, 'preview', DAY))

    def test_every_collection_evidence_must_be_valid(self):
        p = packet(); p['preview']['snapshot']['sources'].append({'collected_at': DAY+'T14:43:01+08:00'})
        with self.assertRaises(ValueError): c.ready(p, 'preview', DAY)

    def test_same_day_phase_version_quantity_guards_remain(self):
        p = packet(); p['simulation']['preview_executed'] = '2026-12-02'; self.assertFalse(c.ready(p, 'preview', DAY))
        p = packet(); p['preview']['snapshot']['date'] = '2026-12-02'; self.assertFalse(c.ready(p, 'preview', DAY))
        p = packet(); p['preview']['rule_version'] = 'old'; self.assertFalse(c.ready(p, 'preview', DAY))
        p = packet(); p['preview']['ic_target']['IC2612'] = 5
        with self.assertRaises(ValueError): c.ready(p, 'preview', DAY)

    def test_close_unchanged_without_intraday_collection_evidence(self):
        p = packet(); p['close']['snapshot']['asof'] = DAY+'T15:00:00+08:00'; p['close']['snapshot']['sources'] = [{'url': 'official-csv'}]
        self.assertTrue(c.ready(p, 'close', DAY))
        p['simulation']['reviewed_date'] = '2026-12-02'; self.assertFalse(c.ready(p, 'close', DAY))

    def coordinate(self, p, now, check=True):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)/'data'; d.mkdir(); path = d/'ic_mo_strategy.json'; path.write_text(json.dumps(p)); before = path.read_bytes()
            active, call, persist, served = Mock(return_value=False), Mock(), Mock(), Mock(return_value=check)
            result = c.coordinate(t, 'preview', now, {DAY+'-preview': 'accepted'}, persist,
                                  active=active, call=call, check=served, trading=lambda d: True)
            self.assertEqual(path.read_bytes(), before)
            active.assert_not_called(); call.assert_not_called(); persist.assert_not_called()
            return result, served

    def test_publication_wait_does_not_age_saved_quote_or_dispatch(self):
        now = dt.datetime(2026, 12, 3, 14, 46, tzinfo=c.TZ)
        result, served = self.coordinate(packet(), now)
        self.assertEqual(result['state'], 'ready'); served.assert_called_once()
        self.assertEqual(result['reference_time'], DAY+'T14:40:00+08:00')
        result, served = self.coordinate(packet(), now, check=False)
        self.assertEqual(result['state'], 'publication_pending'); served.assert_called_once()

    def test_after_1500_never_sends_expired_signal(self):
        result, served = self.coordinate(packet(), dt.datetime(2026, 12, 3, 15, 0, tzinfo=c.TZ))
        self.assertEqual(result['state'], 'skip_window'); served.assert_not_called()

    def test_executed_invalid_packet_does_not_dispatch_again(self):
        p = packet(); p['preview']['snapshot']['sources'] = []
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)/'data'; d.mkdir(); (d/'ic_mo_strategy.json').write_text(json.dumps(p))
            active, call, persist = Mock(), Mock(), Mock()
            with self.assertRaises(ValueError):
                c.coordinate(t, 'preview', dt.datetime(2026, 12, 3, 14, 46, tzinfo=c.TZ), {}, persist,
                             active=active, call=call, trading=lambda d: True)
            active.assert_not_called(); call.assert_not_called(); persist.assert_not_called()

    def test_old_incident_packet_remains_immutable_under_new_window(self):
        p = packet('14:33:00', '14:35:07')
        result, served = self.coordinate(p, dt.datetime(2026, 12, 3, 14, 46, tzinfo=c.TZ))
        self.assertEqual(result['state'], 'existing_preview_outside_new_window'); served.assert_not_called()
        path = ROOT/'data/ic_mo_strategy.json'; before = path.read_bytes(); real = json.loads(before)
        if real['preview']['snapshot']['asof'] == DAY+'T14:33:00+08:00':
            self.assertFalse(c.ready(real, 'preview', DAY))
        self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), hashlib.sha256(before).digest())

class PreviewWriterFallback(unittest.TestCase):
    def decide(self, p, hour, minute, next_day=False):
        now = dt.datetime(2026, 12, 4 if next_day else 3, hour, minute, tzinfo=c.TZ)
        before = copy.deepcopy(p)
        try:
            return c.preview_writer_action(p, dt.date.fromisoformat(DAY), now)
        finally:
            self.assertEqual(p, before)

    def test_missing_preview_allows_fallback_only_in_collection_window(self):
        for absent in (None, '2026-12-02'):
            p = packet(); p['simulation']['preview_executed'] = absent
            if absent:
                p['preview']['snapshot']['date'] = absent
            else:
                p['preview'] = None
            for minute in (43, 48, 59):
                with self.subTest(absent=absent, minute=minute):
                    self.assertEqual(self.decide(p, 14, minute), 'collect')
            for hour, minute in ((14, 42), (15, 0)):
                with self.subTest(hour=hour, minute=minute), self.assertRaisesRegex(ValueError, 'no collection'):
                    self.decide(p, hour, minute)

    def test_repeated_or_delayed_fallback_only_verifies_valid_saved_packet(self):
        self.assertEqual(self.decide(packet(), 14, 48), 'verify_only')
        self.assertEqual(self.decide(packet(), 15, 0), 'verify_only')

    def test_invalid_same_day_or_partial_metadata_never_replays(self):
        p = packet('14:39:00'); partial = copy.deepcopy(p)
        partial['preview'] = None
        marker_missing = packet(); marker_missing['simulation']['preview_executed'] = None
        for candidate in (p, partial, marker_missing):
            with self.assertRaisesRegex(ValueError, 'do not replay'):
                self.decide(candidate, 14, 48)

    def test_cross_date_after_runner_entry_never_replays(self):
        with self.assertRaisesRegex(ValueError, 'crossed trading date'):
            self.decide(packet(), 14, 48, next_day=True)


class CloseWriterSchedule(unittest.TestCase):
    def test_schedules_replace_old_triggers_and_match_runtime_modes(self):
        import re
        from ic_mo_update import CLOSE_SCHEDULES, workflow_mode
        text=(ROOT/'.github/workflows/ic-mo-signal.yml').read_text()
        specs=re.findall(r"- cron: '([^']+)'",text)
        now=dt.datetime(2026,12,18,17,30,tzinfo=c.TZ)
        self.assertEqual({s for s in specs if workflow_mode('',s,now)=='close'},CLOSE_SCHEDULES)
        self.assertNotIn('30,40,50 8 * * 1-5',specs)
        self.assertNotIn('10 12,14 * * 1-5',specs)
        def expand(field):
            for part in field.split(','):
                pair, _, stride=part.partition('/')
                lo, _, hi=pair.partition('-')
                yield from range(int(lo),int(hi or lo)+1,int(stride or '1'))
        slots=[]
        for spec in CLOSE_SCHEDULES:
            mm,hh,dom,mon,dow=spec.split()
            self.assertEqual((dom,mon,dow),('*','*','1-5'))
            slots.extend((h+8)*60+m for h in expand(hh) for m in expand(mm))
        self.assertEqual(sorted(slots),list(range(16*60+30,17*60+16,5))+list(range(17*60+45,23*60+46,30)))
        block=text.split("python3 - <<'PY'\n",1)[1].split('\n          PY',1)[0]
        from textwrap import dedent
        compile(dedent(block),'workflow-close','exec')

    def test_close_skips_holidays_and_early_runs_and_never_replays_saved_close(self):
        from unittest.mock import patch
        p=packet();p['close']['snapshot']['asof']=DAY+'T15:00:00+08:00'
        now=dt.datetime.fromisoformat(DAY+'T16:30:00+08:00')
        with patch.object(c,'is_trading_day',return_value=False):
            self.assertEqual(c.close_writer_action(p,now),'skip_window')
        with patch.object(c,'is_trading_day',return_value=True):
            self.assertEqual(c.close_writer_action(p,now-dt.timedelta(minutes=1)),'skip_window')
            self.assertEqual(c.close_writer_action(p,now),'verify_only')
            p['simulation']['reviewed_date']=None
            with self.assertRaisesRegex(ValueError,'do not replay'):c.close_writer_action(p,now)
            p['latest']='2026-12-02';p['close']=None
            self.assertEqual(c.close_writer_action(p,now),'collect')

    def test_cloud_close_never_dispatches_even_if_nothing_running(self):
        p=packet();p['close']=None
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)/'data';d.mkdir();path=d/'ic_mo_strategy.json';path.write_text(json.dumps(p));old=path.read_bytes()
            active, call,persist,check=Mock(),Mock(),Mock(),Mock()
            for ts, followup in [('T16:30:00+08:00',True),('T23:55:00+08:00',False)]:
                r=c.coordinate(t,'close',dt.datetime.fromisoformat(DAY+ts),{},persist,active=active,call=call,check=check,trading=lambda d: True)
                self.assertEqual(r['state'],'awaiting_scheduled_close');self.assertEqual('followup_at' in r,followup)
            for fn in (active,call,persist,check):fn.assert_not_called()
            self.assertEqual(path.read_bytes(),old)


if __name__ == '__main__': unittest.main()
