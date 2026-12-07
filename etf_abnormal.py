"""Daily excess ETF turnover, using only comparable native minute endpoints."""
from math import isfinite

from backend_common import ETF_GROUPS

VERSION = 'etf-abnormal-20d-2x-v1'
LOOKBACK = 20
CODES = {code for _, codes in ETF_GROUPS for code in codes}
TIMES = tuple(f'{m//60:02d}{m%60:02d}' for start, end in ((570, 690), (781, 900)) for m in range(start, end + 1))
TIMES_242 = TIMES[:121] + ('1300',) + TIMES[121:]


def minute_amounts(packet, date):
    """Return integer amounts (10,000 yuan per unit), or no eligible sample."""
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
        if not isinstance(ticks, list) or tuple(ticks) not in (TIMES, TIMES_242) or not isinstance(values, list) or len(values) != len(ticks):
            return None
        if not all(type(v) in (int, float) and isfinite(v) and v >= 0 for v in values):
            return None
        sample[code] = tuple(round(v * 10000) for t, v in zip(ticks, values) if t != '1300')
    return sample


def summarize(current, previous):
    """Aggregate excess over the same-minute median, not the full bar amount."""
    if current is None or len(previous) != LOOKBACK or any(day is None for day in previous):
        return None
    # Twice the median and twice the excess are integers, even for half-tick medians.
    groups = {}
    total = 0
    for name, codes in ETF_GROUPS:
        group = 0
        for code in codes:
            for amount, samples in zip(current[code], zip(*(day[code] for day in previous))):
                ordered = sorted(samples)
                twice_median = ordered[9] + ordered[10]
                if twice_median and amount >= twice_median:
                    group += 2 * amount - twice_median
        groups[name] = group / 20000
        total += group
    return {'total_yi': total / 20000, 'groups_yi': groups}
