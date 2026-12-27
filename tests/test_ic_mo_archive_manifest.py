import json
import tempfile
import unittest
from pathlib import Path

import ic_mo_archive_manifest as manifest

ROOT = Path(__file__).resolve().parents[1]


class ArchiveManifest(unittest.TestCase):
    def test_current_resolves_through_packet_pointer(self):
        current = manifest.resolve_current(ROOT)
        packet = manifest.load_packet(ROOT)
        refresh = packet['history_refresh']
        self.assertEqual(current['path'], refresh['path'])
        self.assertEqual(current['rule_version'], packet['rule_version'])
        self.assertAlmostEqual(
            current['metrics']['terminal_equity'],
            refresh['metrics']['terminal_equity'], places=2)

    def test_manifest_covers_every_ledger_on_disk(self):
        doc = manifest.build(ROOT)
        on_disk = {
            p.relative_to(ROOT).as_posix()
            for p in (ROOT / 'data/ic_mo_archive').iterdir()
            if p.is_file() and 'close-history' in p.name
        }
        listed = {l['file'] for l in doc['ledgers']}
        self.assertEqual(listed, on_disk)
        currents = [l for l in doc['ledgers'] if l['role'] == 'current']
        self.assertEqual(len(currents), 1)
        self.assertTrue(currents[0]['file'].endswith('rolln6-close-history.json'))

    def test_check_passes_on_real_repo(self):
        self.assertEqual(manifest.check(ROOT), [])

    def test_roles_and_legacy_pairing(self):
        doc = manifest.build(ROOT)
        c95 = next(l for l in doc['ledgers'] if l['strategy_code'] == 'C95')
        self.assertEqual(c95['role'], 'alternative')
        b30 = next(l for l in doc['ledgers'] if 'B30S60' in l['rule_version'])
        self.assertEqual(b30['role'], 'experimental')
        for suffix in ('iv30-close-history-verified.json',
                       'ungated-close-history-verified.json'):
            ledger = next(x for x in doc['ledgers'] if x['file'].endswith(suffix))
            self.assertTrue(ledger['verification'].endswith('verification.json'))
            self.assertTrue(ledger['database'].endswith('history-versions.sqlite3'))

    def test_drift_is_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'data/ic_mo_archive').mkdir(parents=True)
            packet = {
                'rule_version': 'V-NEW',
                'history_refresh': {
                    'rule_version': 'V-NEW',
                    'path': 'data/ic_mo_archive/led.json',
                    'metrics': {'terminal_equity': 1.0, 'days': 1},
                },
            }
            (root / 'data/ic_mo_strategy.json').write_text(json.dumps(packet))
            (root / 'data/ic_mo_archive/led.json').write_text(json.dumps({
                'rule_version': 'V-OLD', 'rows': [],
                'metrics': {'terminal_equity': 1.0, 'days': 1},
            }))
            self.assertRaises(ValueError, manifest.resolve_current, root)
            problems = manifest.check(root)
            self.assertTrue(any('rule_version' in p for p in problems))


if __name__ == '__main__':
    unittest.main()
