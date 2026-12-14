import base64
import copy
import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from statistics import median
import unittest
import zlib

from archive_index import build
from etf_abnormal import CODES, EXCLUDED, TIMES, TIMES_242, VERSION, live_summary, minute_amounts, summarize

ROOT = Path(__file__).resolve().parents[1] / 'data'


class AbnormalTurnover(unittest.TestCase):
    def test_cutoff_at_twice_median_and_only_excess(self):
        base = [{c: (10,)*5 + (10, 20, 0, 1 if i < 10 else 2) + (10,)*232 for c in CODES} for i in range(20)]
        values = {c: (999,)*5 + (20, 39, 100, 3) + (0,)*227 + (999,)*5 for c in CODES}
        a = summarize(values, base)
        self.assertAlmostEqual(a['total_yi'], 22 * 11.5 / 10000)
        self.assertAlmostEqual(a['total_yi'], sum(a['groups_yi'].values()))
        ticks, detail, excluded = json.loads(zlib.decompress(base64.b64decode(a['minutes_deflate'])))
        self.assertEqual(excluded, ['0930','0931','0932','0933','0934','1300','1456','1457','1458','1459','1500'])
        self.assertEqual((ticks[4:6], ticks[-6:-4]), ([None, '0935'], ['1455', None]))
        self.assertEqual(sum(sum(row[1]) for row in detail)/20000,a['total_yi'])
        self.assertTrue(all(row[1][:5] == row[1][-5:] == [0]*5 for row in detail))
        self.assertIsNone(summarize(values, base[:-1]))
        self.assertIsNone(summarize(values, base[:-1] + [None]))
        self.assertIsNone(summarize({c: (99,)*5 for c in CODES}, base))
        self.assertEqual(summarize({c: (0,)*6 for c in CODES}, base)['total_yi'], 0)

    def test_live_and_archive_share_basis_and_totals(self):
        index=json.loads((ROOT/'archive-index.json').read_bytes())
        date='2026-12-14'
        live=json.loads((ROOT/'minutes'/f'{date}.json').read_bytes())
        full=live_summary(ROOT,live,date)
        self.assertEqual(full,index['records'][date]['abnormal_turnover'])
        partial=copy.deepcopy(live)
        for r in partial['members'].values():
            r['t']=r['t'][:8]; r['a']=r['a'][:8]
        part=live_summary(ROOT,partial,date)
        self.assertEqual(part['through'],'0937')
        unpack=lambda s:json.loads(zlib.decompress(base64.b64decode(s['minutes_deflate'])))
        self.assertEqual(unpack(part)[1],[[a[:8],b[:8]] for a,b in unpack(full)[1]])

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
        for date, expected in [('2026-11-03', '952.17'), ('2026-11-20', '867.03'), ('2026-12-04', '535.45'), ('2026-12-07', '200.01'), ('2026-12-10', '210.26')]:
            i = index['dates'].index(date)
            data = []
            for d in index['dates'][i-20:i+1]:
                raw = (ROOT / 'minutes' / (d + '.json')).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), index['records'][d]['minutes_sha256'])
                data.append({c: dict(zip(row['t'], row['a'])) for c, row in json.loads(raw, parse_float=Decimal)['members'].items()})
            excess = Decimal(0)
            for c in CODES:
                for t in TIMES:
                    if t in EXCLUDED:
                        continue
                    med = median(h[c][t] for h in data[:-1])
                    v = data[-1][c][t]
                    if med > 0 and v >= med * 2:
                        excess += v - med
            self.assertEqual(excess, Decimal(str(index['records'][date]['abnormal_turnover']['total_yi'])))
            self.assertEqual(str(excess.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)), expected)
