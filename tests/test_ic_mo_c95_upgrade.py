import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

import ic_mo_c95_upgrade as c
import ic_mo_coordinator as coordinator
import ic_mo_engine as engine
import ic_mo_forward_watch as watch
import ic_mo_update as update

ROOT = Path(__file__).resolve().parents[1]


class C95Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_raw = (ROOT / c.BEFORE).read_bytes()
        cls.old = json.loads(cls.old_raw)
        cls.p = json.loads((ROOT / 'data/ic_mo_strategy.json').read_bytes())
        cls.h = json.loads((ROOT / c.ARCHIVE).read_bytes())

    def test_parameters_and_execution(self):
        p = self.p
        self.assertEqual(p['config'], dict(self.old['config'], put_cover=.95))
        self.assertEqual(engine.CFG, p['config'])
        self.assertEqual(p['strategy_code'], 'C95')
        self.assertEqual(p['policy']['version'], p['rule_version'])
        cut = self.h['metrics']['end']
        if p['latest'] == cut:
            self.assertEqual(p['simulation']['state'], p['history_refresh']['terminal_state'])
            self.assertIsNone(p['simulation']['pending'])
            self.assertEqual(p['simulation']['events'][-1]['trades'], [])
            self.assertEqual(p['simulation']['events'][-1]['phase'], 'history_rebase')
            for phase in ('close','preview'):
                self.assertEqual(p[phase]['reference_time'], self.old[phase]['reference_time'])
                self.assertEqual(p[phase]['display_published_at'], self.old[phase].get('display_published_at') or self.old[phase]['published_at'])
                self.assertTrue(coordinator.ready(p, phase, cut))

    def test_replayed_history_and_old_archive(self):
        p, h = self.p, self.h
        self.assertEqual(p['history_refresh']['before_sha256'], hashlib.sha256(self.old_raw).hexdigest())
        self.assertEqual(h['rule_version'], p['rule_version'])
        self.assertEqual(p['history_refresh']['metrics'], h['metrics'])
        self.assertEqual(len(h['rows']), 1062)
        self.assertEqual(len({r['date'] for r in h['rows']}), 1062)
        self.assertAlmostEqual(h['rows'][-1]['equity'], 14811466, places=3)
        self.assertEqual(sum(len(r['trades']) for r in h['rows']), 913)
        for row in h['rows']:
            self.assertEqual(row['rule_version'], p['rule_version'])
        with sqlite3.connect(f'file:{ROOT / c.DATABASE}?mode=ro', uri=True) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(), ('ok',))
            for version in (p['rule_version'], self.old['rule_version']):
                self.assertGreater(db.execute('SELECT count(*) FROM history WHERE version=?',(version,)).fetchone()[0], 1000)

    def test_forward_seed_and_ui_revision(self):
        p = self.p
        self.assertEqual(p[watch.KEY]['variants_hash'], watch.digest(watch.VARIANTS))
        self.assertEqual(watch.VARIANTS['b01_delta75']['put_cover'], .75)
        self.assertEqual(p[watch.KEY]['seed']['state'], p['history_refresh']['terminal_state'])
        html=(ROOT/'futures-preview.html').read_text()
        self.assertIn('C95 固定目标覆盖 IC 名义额 95%',html)
        rev=html.split('ic_mo_panel.js?v=',1)[1].split('"',1)[0]
        self.assertIn(f"'futures-preview.html':'{rev}'",(ROOT/'dashboard.html').read_text())
