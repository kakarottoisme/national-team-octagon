"""Daily excess ETF turnover, using only comparable native minute endpoints."""
import base64
import json
import zlib
from math import isfinite

from backend_common import ETF_GROUPS, LARGE_MINUTE_EXCEPTIONS

VERSION = 'etf-abnormal-group-threshold-20d-skip5-v3'
LOOKBACK = 20
SESSION_EDGE_MINUTES = 5
CODES = {code for _, codes in ETF_GROUPS for code in codes}
TIMES = tuple(f'{m//60:02d}{m%60:02d}' for start, end in ((570, 690), (781, 900)) for m in range(start, end + 1))
TIMES_242 = TIMES[:121] + ('1300',) + TIMES[121:]
EXCLUDED = frozenset(TIMES[:SESSION_EDGE_MINUTES] + TIMES[-SESSION_EDGE_MINUTES:])


def minute_amounts(packet, date, *, partial=False):
    """Validate native minute samples; live takes the common contiguous prefix."""
    members = packet.get('members')
    if not isinstance(members, dict) or set(members) != CODES:
        return None
    sample = {}
    for code, row in members.items():
        if not isinstance(row, dict) or str(row.get('date', '')).replace('-', '') != date.replace('-', ''):
            return None
        if row.get('interval_minutes', 1) != 1 or row.get('interpolated', False):
            return None
        ticks, values = row.get('t'), row.get('a')
        if not isinstance(ticks, list) or not ticks or not isinstance(values, list) or len(values) != len(ticks):
            return None
        span = tuple(ticks)
        if span not in ((TIMES[:len(span)], TIMES_242[:len(span)]) if partial else (TIMES, TIMES_242)):
            return None
        if not all(type(v) in (int, float) and isfinite(v) and v >= 0 for v in values):
            return None
        sample[code] = tuple(round(v * 10000) for t, v in zip(ticks, values) if t != '1300')
    count = min(map(len, sample.values()))
    return {code: row[:count] for code, row in sample.items()}


def summarize(current, previous):
    """Gate on the group amount, then subtract the median of past group amounts."""
    if current is None or len(previous) != LOOKBACK or any(day is None for day in previous):
        return None
    count = len(next(iter(current.values())))
    if not any(t not in EXCLUDED for t in TIMES[:count]):
        return None
    groups, detail = {}, []
    for name, codes in ETF_GROUPS:
        threshold = LARGE_MINUTE_EXCEPTIONS.get(name, 1) * 10000
        basis, excess = [0]*count, [0]*count
        for i, tick in enumerate(TIMES[:count]):
            if tick in EXCLUDED:
                continue
            actual = sum(current[code][i] for code in codes)
            ordered = sorted(sum(day[code][i] for code in codes) for day in previous)
            basis[i] = ordered[LOOKBACK//2-1] + ordered[LOOKBACK//2]
            if actual > threshold:
                excess[i] = 2 * actual - basis[i]
        groups[name] = sum(excess) / 20000
        detail.append([basis, excess])
    ticks = [t if t not in EXCLUDED else None for t in TIMES[:count]]
    packed = base64.b64encode(zlib.compress(json.dumps([ticks, detail, sorted(EXCLUDED | {'1300'})], separators=(',', ':')).encode())).decode('ascii')
    return {'total_yi': round(sum(groups.values()), 5), 'groups_yi': groups,
            'through': TIMES[count-1], 'minutes_deflate': packed}


def live_summary(directory, packet, date):
    """Use the same preceding archive days as the daily index, never the current day."""
    index = json.loads((directory / 'archive-index.json').read_bytes())
    dates = [day for day in index['dates'] if day < date][-LOOKBACK:]
    previous = []
    for day in dates:
        raw = json.loads((directory / 'minutes' / (day+'.json')).read_bytes())
        previous.append(minute_amounts(raw, day))
    return summarize(minute_amounts(packet, date, partial=True), previous)
