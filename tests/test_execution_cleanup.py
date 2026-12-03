"""Deterministic cleanup checks: original math, one batch, one writer, no live source."""
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import yaml
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview-tools'))
import turnover_update as turnover
import ic_mo_coordinator as coordinator
import etf_group_backfill as grouped
BASE='3b9319180b994ab803bedf3d2682eb908651b20b'

class Cleanup(unittest.TestCase):
    def test_one_batch_two_outputs_and_no_archives(self):
        calls=[]
        h={'window':['2026-11-01','2026-11-30'],'n_days':20}
        b={'generated_at':'fixed','codes':{'sh510050':{'curve':[.1,.5,1]}}}
        def build(cache):
            calls.append(cache)
            return {},{},h,b,{},{}
        with tempfile.TemporaryDirectory() as t:
            result=turnover.update(t,builder=build)
            self.assertEqual(len(calls),1)
            self.assertEqual(json.loads((Path(t)/'preview-data/turnover-history.json').read_text()),h)
            self.assertEqual(json.loads((Path(t)/'preview-data/turnover-baseline.json').read_text()),b)
            self.assertFalse((Path(t)/'data').exists())
            self.assertEqual(len(result['outputs']),2)
    def test_failed_batch_keeps_both_previous_outputs(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)/'preview-data';d.mkdir()
            for name in turnover.OUTPUTS.values():(d/name).write_bytes(b'old-valid')
            def fail(cache):raise ValueError('incomplete source')
            with self.assertRaises(ValueError):turnover.update(t,builder=fail)
            self.assertTrue(all((d/name).read_bytes()==b'old-valid' for name in turnover.OUTPUTS.values()))
    def test_legacy_helpers_are_byte_identical_and_not_loaded(self):
        old=subprocess.check_output(['git','show',BASE+':futures-preview.html'],cwd=ROOT,text=True)
        body=old.split('function validAccountDate(',1)[1].split('window.replayExpectedHoldings=replayExpectedHoldings;',1)[0]
        current=(ROOT/'ic_legacy_compat.js').read_text()
        self.assertIn('function validAccountDate('+body+'window.replayExpectedHoldings=replayExpectedHoldings;',current)
        html=(ROOT/'futures-preview.html').read_text()
        self.assertNotIn('function validAccountDate(',html)
        self.assertNotIn('src="ic_legacy_compat.js',html)
        self.assertIn('ic_mo_panel.js?v=',html)
    def test_original_generator_outputs_identical(self):
        old=types.ModuleType('original_generator');old.__file__=str(ROOT/'etf_group_backfill.py')
        exec(subprocess.check_output(['git','show',BASE+':etf_group_backfill.py'],cwd=ROOT,text=True),old.__dict__)
        dates=[(dt.date(2026,10,20)+dt.timedelta(days=n)).isoformat() for n in range(30)]
        def download(cache,code,scale):
            times=grouped.TIMES if scale==5 else ['1030','1130','1400','1500']
            rows=[{'day':d+' '+t[:2]+':'+t[2:]+':00','close':'1.23','amount':str(100000000 if scale==5 else 1200000000)} for d in dates for t in times]
            return rows,{'source':'deterministic-test','rows':len(rows)}
        class Clock(dt.datetime):
            @classmethod
            def now(cls,tz=None):return cls(2026,12,2,17,0,tzinfo=tz)
        with tempfile.TemporaryDirectory() as t,patch.object(dt,'datetime',Clock),patch.object(grouped,'download',download),patch.object(old,'download',download):
            self.assertEqual(grouped.generate(Path(t)),old.generate(Path(t)))
    def test_workflow_runs_generator_once_preserves_other_schedule(self):
        current=yaml.safe_load((ROOT/'.github/workflows/preview-data.yml').read_text())
        old=yaml.safe_load(subprocess.check_output(['git','show',BASE+':.github/workflows/preview-data.yml'],cwd=ROOT,text=True))
        self.assertEqual(current.get(True),old.get(True))
        steps=current['jobs']['refresh']['steps']
        runs=[s for s in steps if 'turnover_update.py' in s.get('run','')]
        self.assertEqual(len(runs),1);self.assertEqual(runs[0]['timeout-minutes'],4)
        self.assertFalse(any('turnover_baseline.py' in s.get('run','') or 'turnover_history.py' in s.get('run','') for s in steps))
    def packet(self):return json.loads((ROOT/'data/ic_mo_strategy.json').read_text())
    def execute(self,mode='preview',active=False,check=True,state=None,call=None,minute=40):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)/'data';d.mkdir();(d/'ic_mo_strategy.json').write_text(json.dumps(self.packet()))
            return coordinator.coordinate(t,mode,dt.datetime(2026,12,2,14 if mode=='preview' else 17,minute,tzinfo=coordinator.TZ),state if state is not None else {},lambda s:None,active=lambda:active,call=call or (lambda *a:None),check=lambda *a,**k:check,trading=lambda d:True)
    def test_ready_requires_same_day_actual_phase_and_publication(self):
        self.assertEqual(self.execute()['state'],'ready')
        self.assertEqual(self.execute(check=False)['state'],'publication_pending')
        self.assertEqual(self.execute(mode='close')['state'],'ready')
        p=self.packet();p['simulation']['preview_executed']='2026-12-01'
        self.assertFalse(coordinator.ready(p,'preview','2026-12-02'))
        p=self.packet();p['preview']['snapshot']['asof']='2026-12-02T14:20:00+08:00'
        self.assertFalse(coordinator.ready(p,'preview','2026-12-02'))
    def test_active_all_branch_run_blocks_dispatch(self):
        with patch.object(coordinator,'ready',return_value=False):
            calls=[];r=self.execute(active=True,call=lambda *a:calls.append(a))
            self.assertEqual(r['state'],'existing_writer');self.assertFalse(calls)
    def test_dispatch_once_unknown_result_never_replayed(self):
        with patch.object(coordinator,'ready',return_value=False):
            calls=[];state={}
            self.assertEqual(self.execute(state=state,call=lambda *a:calls.append(a))['state'],'writer_requested')
            self.assertEqual(self.execute(state=state,call=lambda *a:calls.append(a))['state'],'dispatch_already_reserved')
            self.assertEqual(len(calls),1);self.assertIn('mode=preview',calls[0])
            state={}
            def fail(*a):raise ValueError('transport outcome unknown')
            with self.assertRaises(ValueError):self.execute(state=state,call=fail)
            self.assertEqual(state['2026-12-02-preview'],'reserved')
            self.assertEqual(self.execute(state=state)['state'],'dispatch_already_reserved')
    def test_no_local_compute_or_data_write(self):
        src=(ROOT/'ic_mo_coordinator.py').read_text()
        self.assertNotIn('import ic_mo_update',src)
        self.assertNotIn('git push',src)
        self.assertNotIn('holdings.json',src)
    def test_existing_early_executed_preview_never_dispatches_again(self):
        import copy
        p=self.packet();day='2026-12-03';p['simulation']['preview_executed']=day;p['preview']=copy.deepcopy(p['preview']);p['preview']['snapshot'].update(date=day,asof=day+'T14:33:00+08:00');p['preview']['rule_version']=p['rule_version']
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)/'data';d.mkdir();f=d/'ic_mo_strategy.json';f.write_text(json.dumps(p));raw=f.read_bytes();calls=[]
            r=coordinator.coordinate(t,'preview',dt.datetime(2026,12,3,14,45,tzinfo=coordinator.TZ),{},lambda s:None,active=lambda:False,call=lambda *a:calls.append(a),check=lambda *a,**k:True,trading=lambda d:True)
            self.assertEqual(r['state'],'existing_preview_outside_new_window');self.assertFalse(calls);self.assertEqual(raw,f.read_bytes())
    def test_preview_ready_uses_new_reference_boundary(self):
        import copy
        p=self.packet();day='2026-12-03';p['simulation']['preview_executed']=day;p['preview']=copy.deepcopy(p['preview']);p['preview']['snapshot']['date']=day;p['preview']['rule_version']=p['rule_version']
        for time,want in [('14:39:59',False),('14:40:00',True),('14:43:00',True),('15:00:00',False)]:
            p['preview']['snapshot']['asof']=day+'T'+time+'+08:00';self.assertEqual(coordinator.ready(p,'preview',day),want)
    def test_checks_each_active_status_across_branches(self):
        calls=[]
        def call(*args):
            calls.append(args)
            return json.dumps({'path':'.github/workflows/ic-mo-signal.yml','state':'active'} if not args[1].endswith('/runs') else {'total_count':int('status=requested' in args)})
        self.assertTrue(coordinator.workflow_active(call))
        self.assertEqual(len(calls),6)
        self.assertTrue(all(not any('branch=' in a for a in args) for args in calls))

if __name__=='__main__':unittest.main()
