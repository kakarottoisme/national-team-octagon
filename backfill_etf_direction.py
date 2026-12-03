#!/usr/bin/env python3
"""Build historical ETF direction proxies from dated Sina bars and old quote archives."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from backend_common import ETF_GROUPS
from backend_io import write_json_atomic

ROOT = Path(__file__).resolve().parent
ENDS = [*range(585, 691, 15), *range(795, 901, 15)]
HOURS = [630, 690, 840, 900]
CODES = [c for _, members in ETF_GROUPS for c in members]
PRIMARIES = {members[0] for _, members in ETF_GROUPS}


def load_bars(cache, code, step):
    raw = (cache / f'etf-{step}m-{code}.json').read_bytes()
    result = {}
    for bar in json.loads(raw):
        date, hhmm = bar['day'][:10], bar['day'][11:16]
        h, m = map(int, hhmm.split(':'))
        stamp = h * 60 + m
        day = result.setdefault(date, {})
        if stamp in day:
            raise ValueError(f'duplicate bar: {code} {date} {hhmm}')
        op, cl, low, high, amount = (float(bar[k]) for k in ('open', 'close', 'low', 'high', 'amount'))
        if not all(map(math.isfinite, (op, cl, low, high, amount))) or not (0 < low <= min(op, cl) <= max(op, cl) <= high and amount >= 0):
            raise ValueError(f'invalid bar: {code} {date} {hhmm}')
        day[stamp] = op, cl, amount
    return result, hashlib.sha256(raw).hexdigest()


def ratio_amounts(fine, coarse):
    if set(fine) != set(ENDS) or set(coarse) != set(HOURS):
        raise ValueError('requires all 16 fifteen-minute bars and 4 hourly bars')
    for t in HOURS:
        if abs(math.fsum(fine[k][2] for k in range(t-45, t+1, 15)) - coarse[t][2]) > 1:
            raise ValueError('per-hour turnover mismatch')
    values = []
    for t in ENDS:
        op, close, amount = fine[t]
        base = op if t in (585, 795) else fine[t-15][1]
        values.append((int(close > base) - int(close < base)) * amount)
    return math.fsum(values) / 1e8, math.fsum(row[2] for row in fine.values()) / 1e8


def weight(rows):
    return min(1, max(0, math.fsum(x*y for x,y in rows) / math.fsum(x*x for x,y in rows)))


def build(cache, root=ROOT):
    data = root/'data'
    archive = json.loads((data/'archive-index.json').read_bytes())
    overview = json.loads((data/'historical_overview.json').read_bytes())
    older = json.loads((root/'archive/etf-single-v1/data/historical_overview.json').read_bytes())['days']
    bars, hashes = {}, {}
    for code in CODES:
        for step in (15, 60):
            bars[code,step], hashes[f'{code}-{step}m'] = load_bars(cache, code, step)
    pending, training = {}, {}
    for day in archive['dates']:
        target = overview['days'].get(day, {})
        journal = json.loads((data/'minutes'/f'{day}.json').read_bytes())
        groups = journal['etfs']
        if journal.get('group_version') != 'etf-groups-v1' or not all(groups.get(cc[0], {}).get('members') == list(cc) for _,cc in ETF_GROUPS):
            raise ValueError(f'{day}: group membership mismatch')
        if target.get('net_buy_yi') is not None or all(groups[cc[0]].get('net_buy') is not None for _,cc in ETF_GROUPS):
            continue
        member = {c: ratio_amounts(bars[c,15][day], bars[c,60][day]) for c in CODES}
        for label, cs in ETF_GROUPS:
            published = archive['records'][day]['summary']['各组成交额'][label]
            if abs(math.fsum(member[c][1] for c in cs) - published) > .001:
                raise ValueError(f'{day}: turnover mismatch {label}')
        pending[day] = member
        ref = older.get(day)
        if ref and ref.get('net_covered') == 7 and ref.get('net_buy_yi') is not None:
            den = math.fsum(member[c][1] for c in sorted(PRIMARIES))
            if abs(den - ref['total_amt_yi']) > max(.1, den*.005):
                continue  # Reconstruct all 22; do not anchor to a mismatched seven-ETF day.
            training[day] = (math.fsum(member[c][0] for c in sorted(PRIMARIES))/den, ref['net_buy_yi']/den)
    if len(training) < 10:
        raise ValueError('insufficient seven-ETF reference dates')
    assert len(CODES) == len(set(CODES)) == 22
    details = {}
    for day, member in pending.items():
        anchor = older[day]['net_buy_yi'] if day in training else None
        beta = weight([x for d,x in training.items() if d!=day])
        added = {c: round(beta * v[0], 6) for c,v in member.items() if anchor is None or c not in PRIMARIES}
        total = round((anchor if anchor is not None else 0) + math.fsum(added.values()), 4)
        details[day] = {'total_yi': total, 'group_version': 'etf-groups-v1', 'method': 'sina-15m-signed-turnover-calibrated-v1',
                        'reference_7_etf_yi': anchor, 'reference_snapshot': older.get(day, {}).get('source', {}).get('snapshot_url') if anchor is not None else None,
                        'estimated_members_yi': added, 'shrinkage': round(beta, 10)}
        overview['days'].setdefault(day, {})['net_buy_estimate'] = details[day]
    diag = []
    for d,(x,y) in training.items():
        predicted = x*weight([z for k,z in training.items() if k!=d]);diag.append((abs(predicted-y),abs(y),predicted*y>0))
    overview['net_buy_estimate_provenance'] = {
        'source': 'https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData',
        'parameters': {'symbol': 'ETF code with sh/sz prefix', 'scale': [15, 60], 'ma': 'no', 'datalen': 1023},
        'sha256_by_response': hashes, 'training_dates': list(training),
        'validation': {'direction_match_days_loo': sum(z[2] for z in diag), 'training_dates_count': len(training),
                       'ratio_mae_loo': round(math.fsum(z[0] for z in diag)/len(diag), 6),
                       'ratio_mae_zero': round(math.fsum(z[1] for z in diag)/len(diag), 6)},
        'note': 'Price-direction proxy, not measured order direction. Anchor is measured old seven-ETF sum if available; estimate remaining members. Otherwise estimate all 22. Retrospective calibration, not a tradable signal.',
    }
    return overview, details


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    out, details = build(args.cache)
    if args.apply:
        write_json_atomic(ROOT/'data/historical_overview.json', out, ensure_ascii=False, indent=1)
    print(json.dumps({'days': {d:v['total_yi'] for d,v in details.items()}, 'validation': out['net_buy_estimate_provenance']['validation']}, ensure_ascii=False))
