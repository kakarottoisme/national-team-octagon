import base64
import copy
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from statistics import median
import unittest
import zlib

from archive_index import build
from backend_common import ETF_GROUPS
from etf_abnormal import CODES, TIMES, TIMES_242, VERSION, live_summary, minute_amounts, summarize

ROOT = Path(__file__).resolve().parents[1] / 'data'


class AbnormalTurnover(unittest.TestCase):
    def test_group_threshold_then_signed_difference_from_group_median(self):
        base = [{c: [0]*len(TIMES) for c in CODES} for _ in range(20)]
        values = {c: [0]*len(TIMES) for c in CODES}
        groups = dict(ETF_GROUPS)
        x, y = groups['沪深300'][:2]
        for i, day in enumerate(base):
            day[x][5] = 10000 if i < 10 else 5000
            day[y][5] = 0 if i < 10 else 10000
            day[x][6] = 20000
        values[x][5], values[y][5] = 8000, 7000
        values[x][6] = 12000  # Above 1亿, but below historical median; retain the signed difference.
        values[x][7] = 10000  # Equality at the threshold is not a hit.
        values[x][8] = 9999
        values[x][0], values[x][1], values[x][-2], values[x][-1] = 13000, 10000, 9000, 15000
        for d in base:
            d[x][0], d[x][-1] = 8000, 20000
        values[groups['创业板'][0]][5:7] = [30000, 30001]
        values[groups['科创50'][0]][5:7] = [20000, 20001]
        a = summarize(values, base)
        self.assertEqual(a['groups_yi']['沪深300'], -0.55)
        self.assertEqual(a['groups_yi']['创业板'], 3.0001)
        self.assertEqual(a['groups_yi']['科创50'], 2.0001)
        self.assertEqual(a['total_yi'], 4.4502)
        ticks, detail, excluded = json.loads(zlib.decompress(base64.b64decode(a['minutes_deflate'])))
        self.assertEqual(excluded, ['1300'])
        self.assertEqual(ticks, list(TIMES))
        self.assertEqual(detail[1][0][5:7], [25000, 40000])  # Median of group totals, not sum of per-ETF medians.
        self.assertEqual(detail[1][1][5:9], [5000, -16000, 0, 0])
        self.assertEqual(sum(sum(row[1]) for row in detail)/20000,a['total_yi'])
        self.assertEqual((detail[1][1][:2], detail[1][1][-2:]), ([10000, 0], [0, -10000]))
        self.assertIsNone(summarize(values, base[:-1]))
        self.assertIsNone(summarize(values, base[:-1] + [None]))
        self.assertIsNone(summarize({c: () for c in CODES}, base))
        first = summarize({c: row[:1] for c, row in values.items()}, base)
        self.assertEqual((first['through'], first['total_yi']), ('0930', .5))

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
        for date in ('2026-11-03', '2026-11-20', '2026-12-04', '2026-12-07', '2026-12-10', '2026-12-14'):
            i = index['dates'].index(date)
            data = []
            for d in index['dates'][i-20:i+1]:
                raw = (ROOT / 'minutes' / (d + '.json')).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), index['records'][d]['minutes_sha256'])
                data.append({c: dict(zip(row['t'], row['a'])) for c, row in json.loads(raw, parse_float=Decimal)['members'].items()})
            excess = Decimal(0)
            for name, codes in ETF_GROUPS:
                threshold = {'创业板': 3, '科创50': 2}.get(name, 1)
                for t in TIMES:
                    actual = sum(data[-1][c][t] for c in codes)
                    if actual > threshold:
                        excess += actual - median(sum(h[c][t] for c in codes) for h in data[:-1])
            self.assertEqual(excess, Decimal(str(index['records'][date]['abnormal_turnover']['total_yi'])))
