import json, unittest
from pathlib import Path
import ic_mo_engine as e
import ic_mo_iv as iv

ROOT = Path(__file__).resolve().parents[1]


def pack(near, mid, far, days=(20, 60, 120)):
    return {'IC2601': {'days': days[0], 'close': near}, 'IC2602': {'days': days[1], 'close': mid},
            'IC2603': {'days': days[2], 'close': far}}


class RollN6(unittest.TestCase):
    def test_near_leads_by_one_point(self):
        s = 6000
        # near 3.2% vs held 2.0%: 1pp lead with 3% floor -> back to near month
        p = pack(s * (1 - .032 * 20 / 365), s * (1 - .02 * 60 / 365), s * (1 - .02 * 120 / 365))
        self.assertEqual(e.select_future(p, s, 'IC2603'), 'IC2601')

    def test_near_lead_below_one_point_keeps_far(self):
        s = 6000
        # near 6.6% vs held 6.5%: only a 0.1pp lead and not a double-low tape, so stay put
        p = pack(s * (1 - .066 * 20 / 365), s * (1 - .075 * 60 / 365), s * (1 - .065 * 120 / 365))
        self.assertEqual(e.select_future(p, s, 'IC2603'), 'IC2603')

    def test_double_low_overrides_floor(self):
        s = 6000
        # near 2.4% vs held 1.6%: below 6% on both legs, so back to the near month
        p = pack(s * (1 - .024 * 20 / 365), s * (1 - .02 * 60 / 365), s * (1 - .016 * 120 / 365))
        self.assertEqual(e.select_future(p, s, 'IC2603'), 'IC2601')

    def test_both_below_six_percent_returns_near(self):
        s = 6000
        p = pack(s * (1 - .055 * 20 / 365), s * (1 - .05 * 60 / 365), s * (1 - .04 * 120 / 365))
        self.assertEqual(e.select_future(p, s, 'IC2603'), 'IC2601')

    def test_normal_band_keeps_far(self):
        s = 6000
        p = pack(s * (1 - .07 * 20 / 365), s * (1 - .065 * 60 / 365), s * (1 - .08 * 120 / 365))
        self.assertEqual(e.select_future(p, s, 'IC2603'), 'IC2603')

    def test_deeper_switch_still_wins(self):
        s = 6000
        p = pack(s * (1 - .04 * 20 / 365), s * (1 - .08 * 60 / 365), s * (1 - .03 * 120 / 365))
        self.assertEqual(e.select_future(p, s, 'IC2603'), 'IC2602')

    def test_held_near_is_stable(self):
        s = 6000
        p = pack(s * (1 - .05 * 20 / 365), s * (1 - .07 * 60 / 365), s * (1 - .04 * 120 / 365))
        self.assertEqual(e.select_future(p, s, 'IC2601'), 'IC2601')

    def test_version_chain(self):
        self.assertEqual(iv.version_for_day('2026-12-08'), iv.RULE_VERSION)
        self.assertEqual(iv.version_for_day('2026-12-09'), iv.D_PROTECTION_RULE_VERSION)
        self.assertEqual(iv.version_for_day('2026-12-27'), iv.D_PROTECTION_RULE_VERSION)
        self.assertEqual(iv.version_for_day('2026-12-28'), iv.CURRENT_RULE_VERSION)
        packet = {'rule_version': iv.CURRENT_RULE_VERSION,
                  'd_protection_transition': {'previous_rule': iv.RULE_VERSION, 'effective_date': '2026-12-09'},
                  'rolln6_transition': {'previous_rule': iv.D_PROTECTION_RULE_VERSION, 'effective_date': '2026-12-28'}}
        self.assertTrue(iv.record_version_matches(packet, iv.RULE_VERSION, '2026-12-08'))
        self.assertTrue(iv.record_version_matches(packet, iv.D_PROTECTION_RULE_VERSION, '2026-12-20'))
        self.assertTrue(iv.record_version_matches(packet, iv.CURRENT_RULE_VERSION, '2026-12-28'))
        self.assertFalse(iv.record_version_matches(packet, iv.CURRENT_RULE_VERSION, '2026-12-20'))
        self.assertFalse(iv.record_version_matches(packet, iv.D_PROTECTION_RULE_VERSION, '2026-12-28'))

    def test_published_history_matches_packet(self):
        from ic_mo_roll20_history import metrics
        packet = json.loads((ROOT / 'data/ic_mo_strategy.json').read_bytes())
        refresh = packet['history_refresh']
        self.assertEqual(packet['rule_version'], iv.CURRENT_RULE_VERSION)
        self.assertEqual(packet['policy']['version'], iv.CURRENT_RULE_VERSION)
        self.assertEqual(packet['simulation']['rule_version'], iv.CURRENT_RULE_VERSION)
        self.assertEqual(refresh['rule_version'], iv.CURRENT_RULE_VERSION)
        history = json.loads((ROOT / refresh['path']).read_bytes())
        self.assertEqual(history['rule_version'], iv.CURRENT_RULE_VERSION)
        rows = history['rows']
        self.assertEqual(len(rows), refresh['days'])
        self.assertEqual(rows[0]['date'], '2022-07-22')
        self.assertEqual(rows[-1]['date'], '2026-12-08')
        self.assertAlmostEqual(metrics(rows)['terminal_equity'], refresh['metrics']['terminal_equity'], places=6)
        self.assertAlmostEqual(rows[-1]['equity'], refresh['metrics']['terminal_equity'], places=6)
        self.assertTrue(all(r['rule_version'] == iv.CURRENT_RULE_VERSION for r in rows))
        self.assertEqual(packet['rolln6_transition']['previous_rule'], iv.D_PROTECTION_RULE_VERSION)
        self.assertEqual(packet['rolln6_transition']['effective_date'], '2026-12-28')
        self.assertTrue((ROOT / 'data/ic_mo_archive/roll20-close-history.json').exists())
        self.assertTrue(packet['config'].get('near_adv') == .01 and packet['config'].get('near_low') == .06)


if __name__ == '__main__':
    unittest.main()
