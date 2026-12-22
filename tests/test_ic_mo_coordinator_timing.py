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


class WatchdogPreview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name); (self.root/'data').mkdir(); (self.root/'docs').mkdir()
        self.file = self.root/'data/ic_mo_strategy.json'
        self.doc = self.root/'docs/IC_MO_SIGNAL.md'
        self.packet = json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes())
        from ic_mo_update import next_session
        self.day = next_session(dt.date.fromisoformat(self.packet['latest']))
        self.previous_preview = self.packet.pop('preview')
        self.packet['simulation'].update(preview_saved=None, preview_executed=None)
        self.doc.write_bytes((ROOT/'docs/IC_MO_SIGNAL.md').read_bytes())
        self.file.write_text(json.dumps(self.packet))
        self.state = {}; self.saved = []
        self.active = Mock(return_value=False); self.call = Mock(); self.check = Mock(return_value=True)

    def invoke(self, hm='14:35', **kw):
        now = dt.datetime.fromisoformat(self.day.isoformat()+'T'+hm+':00+08:00')
        return c.coordinate(self.root, 'preview', now, self.state, lambda s:self.saved.append(dict(s)),
                            active=self.active, call=self.call, check=self.check, preview_watchdog=True, **kw)

    def test_busy_then_dispatch_once_same_key_as_primary(self):
        key = self.day.isoformat()+'-preview'
        self.active.return_value = True
        self.assertEqual(self.invoke()['state'], 'existing_writer'); self.call.assert_not_called()
        self.active.return_value = False; before=self.file.read_bytes()
        self.assertEqual(self.invoke('14:40')['state'], 'writer_requested')
        self.assertEqual(self.saved, [{key:'reserved'},{key:'accepted'}])
        self.assertEqual(self.file.read_bytes(),before)
        primary=c.coordinate(self.root,'preview',dt.datetime.combine(self.day,dt.time(14,45),c.TZ),self.state,
                             lambda _:None,active=self.active,call=self.call)
        self.assertEqual(primary['state'], 'dispatch_already_reserved')
        self.call.assert_called_once_with('workflow','run',c.WORKFLOW,'--repo',c.REPO,'--ref','main','-f','mode=preview')

    def test_uncertain_dispatch_not_replayed(self):
        self.call.side_effect=ValueError('unknown')
        with self.assertRaisesRegex(ValueError,'unknown'):self.invoke()
        self.assertEqual(list(self.state.values()),['reserved'])
        self.assertEqual(self.invoke('14:40')['state'],'dispatch_already_reserved')
        self.call.assert_called_once()

    def test_window_and_policy_fail_closed(self):
        for hm in ('14:34','15:00'):
            self.assertEqual(self.invoke(hm)['state'],'skip_window')
        after=lambda:dt.datetime.combine(self.day,dt.time(15),c.TZ)
        self.assertEqual(self.invoke('14:59',dispatch_clock=after)['state'],'skip_window')
        broken=copy.deepcopy(self.packet);broken['policy']['version']='other'
        self.file.write_text(json.dumps(broken))
        with self.assertRaisesRegex(ValueError,'policy inconsistent'):self.invoke()
        self.file.write_text(json.dumps(self.packet));self.doc.write_text('wrong policy')
        with self.assertRaisesRegex(ValueError,'documentation inconsistent'):self.invoke()
        self.call.assert_not_called(); self.assertFalse(self.saved)

    def test_fresh_main_existing_preview_does_not_recollect_or_republish(self):
        valid=copy.deepcopy(self.packet); day=self.day.isoformat()
        record=copy.deepcopy(self.previous_preview); snap=record['snapshot']
        snap.update(date=day,asof=day+'T14:43:00+08:00',sources=[{'collected_at':day+'T14:45:00+08:00'}])
        record['rule_version']=valid['rule_version'];valid['preview']=record
        valid['simulation']['preview_saved']=day
        self.check.return_value=False
        result=self.invoke('14:45',refresh=lambda:self.file.write_text(json.dumps(valid)))
        self.assertEqual(result['state'],'publication_pending')
        self.call.assert_not_called();self.check.assert_called_once();self.assertFalse(self.saved)
        valid['simulation']['preview_saved']=None;self.file.write_text(json.dumps(valid))
        with self.assertRaisesRegex(ValueError,'do not replay'):self.invoke('14:45')
        self.call.assert_not_called()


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

    def close_fixture(self):
        return json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes())

    def test_close_business_date_cross_midnight_and_explicit_guards(self):
        now = dt.datetime(2026,12,22,2,6,tzinfo=c.TZ)
        self.assertEqual(c.close_target_day(now), dt.date(2026,12,21))
        at_16 = now.replace(hour=16,minute=29)
        self.assertEqual(c.close_target_day(at_16), dt.date(2026,12,21))
        self.assertEqual(c.close_target_day(at_16.replace(minute=30)), dt.date(2026,12,22))
        self.assertEqual(c.close_target_day(now,'2026-12-18'), dt.date(2026,12,18))
        for invalid in ('2026-12-22','2026-12-20','20261221','2026-12-99'):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                c.close_target_day(now,invalid)

    def test_close_verifies_existing_stops_partial_and_ignores_older_request(self):
        p=self.close_fixture(); previous=p['latest']
        from ic_mo_update import next_session
        newer=next_session(dt.date.fromisoformat(previous)).isoformat()
        c.validate_close_policy(p)
        self.assertEqual(c.close_writer_action(p,previous),'verify_only')
        self.assertEqual(c.close_writer_action(p,'2026-12-03'),'superseded')
        self.assertEqual(c.close_writer_action(p,newer),'collect')
        broken=copy.deepcopy(p);broken['simulation']['reviewed_date']=newer
        with self.assertRaisesRegex(ValueError,'do not replay'):c.close_writer_action(broken,newer)
        broken=copy.deepcopy(p);broken['simulation']['state']['date']='2026-12-03'
        with self.assertRaisesRegex(ValueError,'not verified'):c.close_writer_action(broken,newer)

    def test_cloud_close_waits_checked_writer_once_reservation_unknown(self):
        p=self.close_fixture()
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)/'data';d.mkdir();path=d/'ic_mo_strategy.json';path.write_text(json.dumps(p));old=path.read_bytes()
            from ic_mo_update import next_session
            day=next_session(dt.date.fromisoformat(p['latest'])).isoformat()
            active,call,persist,check=Mock(return_value=True),Mock(),Mock(),Mock();state={}
            def decide(hm,day=day):
                return c.coordinate(t,'close',dt.datetime.fromisoformat(day+'T'+hm+':00+08:00'),state,persist,active=active,call=call,check=check,trading=lambda d: True)
            self.assertEqual(decide('17:15')['followup_at'],day+'T17:20:00+08:00')
            active.assert_not_called();call.assert_not_called()
            self.assertEqual(decide('17:20')['state'],'existing_writer');call.assert_not_called()
            active.return_value=False
            call.side_effect=ValueError('unknown dispatch')
            with self.assertRaisesRegex(ValueError,'unknown dispatch'):decide('17:30')
            self.assertEqual(state,{day+'-close':'reserved'});persist.assert_called_once_with(state)
            call.assert_called_once_with('workflow','run',c.WORKFLOW,'--repo',c.REPO,'--ref','main','-f','mode=close','-f','close_date='+day)
            self.assertEqual(decide('17:40')['state'],'dispatch_already_reserved');self.assertEqual(call.call_count,1)
            self.assertNotIn('followup_at',decide('23:55'))
            self.assertEqual(path.read_bytes(),old)
            self.assertEqual(decide('18:00',p['latest'])['state'],'ready');self.assertEqual(call.call_count,1)
            broken=copy.deepcopy(p);broken['policy']['version']='old';path.write_text(json.dumps(broken))
            with self.assertRaisesRegex(ValueError,'policy inconsistent'):decide('18:00')
            self.assertEqual(call.call_count,1)

    def test_cloud_close_success_records_once_and_checks_publication(self):
        p=self.close_fixture()
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'data/ic_mo_strategy.json';path.parent.mkdir();path.write_text(json.dumps(p))
            from ic_mo_update import next_session
            day=next_session(dt.date.fromisoformat(p['latest']))
            state={};seen=[];call=Mock();active=Mock(return_value=False)
            def invoke(when,check):
                return c.coordinate(t,'close',dt.datetime.combine(when,dt.time(18),c.TZ),state,lambda s:seen.append(dict(s)),active=active,call=call,check=check,trading=lambda d:True)
            self.assertEqual(invoke(day,Mock())['state'],'writer_requested')
            self.assertEqual(seen,[{day.isoformat()+'-close':'reserved'},{day.isoformat()+'-close':'accepted'}])
            self.assertEqual(invoke(day,Mock())['state'],'dispatch_already_reserved');call.assert_called_once()
            self.assertEqual(invoke(dt.date.fromisoformat(p['latest']),Mock(return_value=False))['state'],'publication_pending');call.assert_called_once()


if __name__ == '__main__': unittest.main()
