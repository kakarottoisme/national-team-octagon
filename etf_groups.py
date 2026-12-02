"""Fixed ETF groups, strict same-date/time aggregation; no network on import."""
import math
from backend_common import ETF_GROUPS, parse_minutes, quote_direction

VERSION = 'etf-groups-v1'
MINUTE_HOSTS = ('https://web.ifzq.gtimg.cn', 'https://ifzq.gtimg.cn')


def session(t):
    return '0930' <= t <= '1130' or '1300' <= t <= '1500'


def fetch_leg(fetch, code):
    last = None
    for host in MINUTE_HOSTS:
        url = host + '/appstock/app/minute/query?code=' + code
        try:
            doc = fetch(url)
        except OSError as exc:
            last = exc
            continue
        raw = doc['data'][code]
        # A bad numeric response is not a source outage. Never silently repair it.
        row = parse_minutes(raw, code)
        keep = [i for i,t in enumerate(row['t']) if session(t)]
        # Difference cumulative amounts only after selecting the defined session.
        chosen = dict(raw)
        chosen['data'] = dict(raw['data'])
        chosen['data']['data'] = [raw['data']['data'][i] for i in keep]
        row = parse_minutes(chosen, code)
        if not row['t'] or row['t'] != sorted(set(row['t'])):
            raise ValueError(code + ': empty/duplicate/unordered session')
        for x in row['a']:
            if not math.isfinite(x) or x < 0:
                raise ValueError(code + ': invalid cumulative amount')
        if not row['pre'] or row['pre'] <= 0:
            raise ValueError(code + ': missing previous close')
        row.update(quote_direction(raw, code, row),source_url=url,interval_minutes=1,interpolated=False)
        return row
    raise ValueError(code + ': both minute endpoints failed') from last


def aggregate(name, codes, legs):
    if any(c not in legs for c in codes):
        raise ValueError(name + ': missing member')
    selected = [legs[c] for c in codes]
    dates = {str(r['date']).replace('-', '') for r in selected}
    if len(dates) != 1:
        raise ValueError(name + ': mixed member dates')
    interval = {r.get('interval_minutes', 1) for r in selected}
    if len(interval) != 1:
        raise ValueError(name + ': mixed bar intervals')
    end = min(r['t'][-1] for r in selected)
    times = [t for t in selected[0]['t'] if t <= end]
    if any([t for t in r['t'] if t <= end] != times for r in selected):
        raise ValueError(name + ': member minutes missing; no zero filling')
    amounts = [round(math.fsum(r['a'][i] for r in selected),4) for i in range(len(times))]
    primary = selected[0]
    nets = [r.get('net_buy') for r in selected]
    return {'date': next(iter(dates)), 't': times, 'p': primary['p'][:len(times)],
            'a': amounts, 'pre': primary['pre'], 'amt': round(math.fsum(amounts),4),
            'net_buy': round(math.fsum(nets),3) if all(n is not None for n in nets) and len({r['t'][-1] for r in selected}) == 1 else None,
            'ob': None, 'os': None, 'px': primary['p'][len(times)-1],
            'members': list(codes), 'member_amt': {c:round(math.fsum(legs[c]['a'][:len(times)]),4) for c in codes},
            'interval_minutes': next(iter(interval)), 'group_version': VERSION,
            'price_kind': 'primary_etf', 'interpolated': False}


def collect(fetch):
    codes = [c for _, group in ETF_GROUPS for c in group]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=5) as pool:
        legs = dict(zip(codes,pool.map(lambda c:fetch_leg(fetch,c),codes)))
    result = {codes[0]:aggregate(name,codes,legs) for name,codes in ETF_GROUPS}
    dates = {r['date'] for r in result.values()}
    if len(dates) != 1:
        raise ValueError('mixed group dates')
    return result, legs
