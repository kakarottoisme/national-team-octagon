import copy
import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from statistics import median
import unittest

from archive_index import build
from etf_abnormal import CODES, TIMES, TIMES_242, VERSION, minute_amounts, summarize

ROOT = Path(__file__).resolve().parents[1] / 'data'


class AbnormalTurnover(unittest.TestCase):
    def test_cutoff_at_twice_median_and_only_excess(self):
        base = [{c: (10, 20, 0, 1 if i < 10 else 2) for c in CODES} for i in range(20)]
        values = {c: (20, 39, 100, 3) for c in CODES}
        a = summarize(values, base)
        self.assertAlmostEqual(a['total_yi'], 22 * 11.5 / 10000)
        self.assertAlmostEqual(a['total_yi'], sum(a['groups_yi'].values()))
        self.assertIsNone(summarize(values, base[:-1]))
        self.assertIsNone(summarize(values, base[:-1] + [None]))
        self.assertEqual(summarize({c: (0, 0, 0, 0) for c in CODES}, base)['total_yi'], 0)

    def test_native_minutes_are_aligned_without_inventing_lunch_tick(self):
        date = '2026-12-07'
        row = {'date': '20261207', 't': list(TIMES_242), 'a': [1] * 242}
        row['a'][121] = 999
        doc = {'members': {c: copy.deepcopy(row) for c in CODES}}
        self.assertTrue(all(v == (10000,) * len(TIMES) for v in minute_amounts(doc, date).values()))
        c = next(iter(CODES))
        doc['members'][c]['t'].pop()
        self.assertIsNone(minute_amounts(doc, date))

    def test_published_backfill_reproduces_archive_and_independent_reference(self):
        index = json.loads((ROOT / 'archive-index.json').read_bytes())
        self.assertEqual(index['abnormal_version'], VERSION)
        self.assertEqual(build(ROOT), index)
        for date, expected in [('2026-11-03', '975.25'), ('2026-11-20', '959.13'), ('2026-12-04', '561.35'), ('2026-12-07', '203.12')]:
            i = index['dates'].index(date)
            data = []
            for d in index['dates'][i-20:i+1]:
                raw = (ROOT / 'minutes' / (d + '.json')).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), index['records'][d]['minutes_sha256'])
                data.append({c: dict(zip(row['t'], row['a'])) for c, row in json.loads(raw, parse_float=Decimal)['members'].items()})
            excess = Decimal(0)
            for c in CODES:
                for t in TIMES:
                    med = median(h[c][t] for h in data[:-1])
                    v = data[-1][c][t]
                    if med > 0 and v >= med * 2:
                        excess += v - med
            self.assertEqual(excess, Decimal(str(index['records'][date]['abnormal_turnover']['total_yi'])))
            self.assertEqual(str(excess.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)), expected)
