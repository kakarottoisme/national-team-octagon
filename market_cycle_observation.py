"""A-share observation only. No scoring, orders, holdings, or file writes."""
import csv
from datetime import date, timedelta
from bisect import bisect_left
import io
import math
import re
import statistics as st
import urllib.request
from functools import lru_cache
from market_calendar import is_trading_day

VERSION = 'cn-observe-1'
INDEX = {
    'sh000016': ('上证50', 'IH', ('510050',)),
    'sh000300': ('沪深300', 'IF', ('510300', '510310', '510330')),
    'sh000905': ('中证500', 'IC', ('510500', '512500')),
    'sh000852': ('中证1000', 'IM', ('512100',)),
    'sz399006': ('创业板指', None, ('159915',)),
    'sh000688': ('科创50', None, ('588000', '588080')),
}
CSV_BASE = 'http://www.cffex.com.cn/sj/hqsj/rtj/'
# IH/IF/IC/IM 2701: CFFEX trading parameters dated 2026-12-02,
# http://www.cffex.com/cn/jycs.html (last trading day: 20270115).
VERIFIED_EXPIRIES = {(2027, 1): date(2027, 1, 15)}


def cffex_close(day):
    ymd = day.replace('-', '')
    url = f'{CSV_BASE}{ymd[:6]}/{ymd[6:]}/{ymd}_1.csv'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=12) as response:
        reader = csv.DictReader(io.StringIO(response.read().decode('gb18030').lstrip('\ufeff')))
        if not {'合约代码', '今收盘', '成交量'} <= set(reader.fieldnames or []):
            raise ValueError('期指日行情字段缺失')
        result = {}
        for row in reader:
            code = row['合约代码'].strip()
            if not re.fullmatch(r'(IH|IF|IC|IM)\d{4}', code):
                continue
            price, volume = number(row['今收盘']), number(row['成交量'])
            if price and price > 0 and volume and volume > 0:
                if code in result:
                    raise ValueError('期指日行情合约重复')
                result[code] = price
    return result


def number(x):
    try:
        value = float(x)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def read_json(path):
    import json
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=64)
def future_expiry(nominal):
    try:
        for offset in range(8):
            day = nominal + timedelta(days=offset)
            if is_trading_day(day):
                return day
    except (OSError, ValueError):
        pass
    return None


def contract_expiry(year, month, calendar):
    first = date(year, month, 1)
    nominal = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
    at = bisect_left(calendar, nominal.isoformat())
    if at < len(calendar):
        return date.fromisoformat(calendar[at])
    return VERIFIED_EXPIRIES.get((year, month)) or future_expiry(nominal)


def basis30(product, spot, quotes, day, calendar):
    if not product or not spot or spot <= 0:
        return None
    points = []
    for code, price in quotes.items():
        if not re.fullmatch(product + r'\d{4}', code) or not price or price <= 0:
            continue
        month = int(code[4:]); year = 2000 + int(code[2:4])
        if not 1 <= month <= 12:
            continue
        expiry = contract_expiry(year, month, tuple(calendar))
        if expiry is None:
            continue
        days = (expiry - date.fromisoformat(day)).days
        if 10 <= days <= 180:
            points.append((days, (spot - price) / spot))
    a = max((p for p in points if p[0] <= 30), default=None)
    b = min((p for p in points if p[0] >= 30), default=None)
    if a is None or b is None:
        return None
    discount = a[1] if a[0] == b[0] else a[1] + (b[1] - a[1]) * (30 - a[0]) / (b[0] - a[0])
    return discount * 365 / 30 * 100


def etf_flow(raw, calendar, funds, stop, window):
    if stop < window:
        return None
    flows = []
    for i in range(stop - window + 1, stop + 1):
        prior, day = calendar[i-1:i+1]
        sizes = []
        for fund in funds:
            prev = raw.get('days', {}).get(prior, {}).get(fund, {})
            this = raw.get('days', {}).get(day, {}).get(fund, {})
            quote = raw.get('quotes', {}).get(day, {}).get(fund, {})
            a, b, volume, amount, close = map(number, (prev.get('tot_vol_wan'), this.get('tot_vol_wan'), quote.get('volume_hand'), quote.get('amount_yuan'), quote.get('close')))
            if prev.get('stat_date') != prior or this.get('stat_date') != day or any(x is None or x <= 0 for x in (a,b,volume,amount,close)):
                return None
            vwap = amount / (volume * 100)
            if not .5 < vwap / close < 2:
                return None
            flows.append((b - a) * 10000 * vwap)
            sizes.append(b * 10000 * close)
    return math.fsum(flows) / math.fsum(sizes) * 100


def price_context(values):
    end = len(values)-1
    def bias(i, n):
        window = values[i-n+1:i+1] if i >= n-1 else []
        return (window[-1] / st.fmean(window) - 1)*100 if window and None not in window else None
    def rsi_at(i):
        w = values[i-14:i+1] if i >= 14 else []
        if not w or None in w:
            return None
        changes = [b-a for a,b in zip(w,w[1:])]
        absolute = sum(abs(x) for x in changes)
        return 100 * sum(max(x,0) for x in changes) / absolute if absolute else 50.
    washed = []
    for i in range(end-62,end+1):
        w = values[i-251:i+1] if i >= 251 else []
        r = rsi_at(i)
        washed.append(None if not w or None in w or r is None else w[-1]/max(w)-1 <= -.15 and r <= 35)
    c, p = values[-1], values[-6]
    return {'bias': {str(n):bias(end,n) for n in (20,60,120,200)},
            'min_bias20': {str(n):min(w) if None not in w else None for n in (20,60) if (w := [bias(i,n) for i in range(end-19,end+1)])},
            'ret5': (c/p-1)*100 if c is not None and p is not None else None,
            'rsi': rsi_at(end), 'washed63': True if True in washed else None if None in washed else False}


def build_observation(prices, as_of, margin, etf, quotes, sse):
    by_code = {c:{r['date']:r['close'] for r in prices[c] if r['date'] <= as_of} for c in INDEX}
    calendar = sorted(by_code['sh000300'])
    if len(calendar)<70 or calendar[-1]!=as_of:
        raise ValueError('A股共同参考日缺失')
    t1,t2 = calendar[-2],calendar[-3]
    def margin_change(n):
        a,b = (number(margin.get(calendar[i])) for i in (-2, -2-n))
        return (a/b-1)*100 if a and b and a>0 and b>0 else None
    m5,m20 = margin_change(5),margin_change(20)
    rows = {}
    for code,(name,product,funds) in INDEX.items():
        px = by_code[code]
        f = price_context([px.get(d) for d in calendar]); ret=f['ret5']
        f.update(name=name, as_of=as_of if as_of in px else None, product=product,
                 basis=basis30(product, px.get(t1), quotes, t1, calendar),
                 flow5=etf_flow(etf,calendar,funds,len(calendar)-3,5),
                 flow20=etf_flow(etf,calendar,funds,len(calendar)-3,20))
        if code == 'sh000300':
            # This is deliberately the earlier cross-index IC confirmation, not IF.
            shared = basis30('IC', by_code['sh000905'].get(t1), quotes, t1, calendar)
            f['shared_ic_basis'] = shared
            f['rule'] = {'name':'短期底部观察', 'window':21, 'position':f['washed63'],
                         'repair':None if f['rsi'] is None else f['rsi']>=45,
                         'confirmation':None if shared is None else shared>=10}
        if code in ('sh000905','sz399006'):
            n,limit,h=(20,-5,63) if code=='sh000905' else (60,-10,21)
            observed = f['min_bias20'][str(n)]
            f['rule'] = {'name':'中期恢复观察' if h==63 else '超跌修复观察','window':h,
                         'position':None if observed is None else observed<=limit,
                         'repair':None if ret is None else ret>0,'confirmation':None}
        rows[code]=f
    chi=by_code['sz399006']; window=calendar[-252:]
    aligned = [(sse.get(d),chi.get(d)) for d in window]
    style=None
    if len(window)==252 and all(a and b and a>0 and b>0 for a,b in aligned):
        raw=[a-b for a,b in aligned]; ratio=[math.log(a/b) for a,b in aligned]
        def z(seq):
            sigma=st.stdev(seq)
            return (seq[-1]-st.fmean(seq))/sigma if sigma else None
        style={'spread':raw[-1],'spread_z':z(raw),'ratio_z':z(ratio),'as_of':as_of}
    return {'version':VERSION,'as_of':as_of,'t1':t1,'t2':t2,'indices':rows,
            'margin20':m20,'margin_acceleration':None if m5 is None or m20 is None else 4*m5-m20,'style':style}


def from_market(cn, root, sse, futures_getter=cffex_close):
    dates=[r['date'] for r in cn['prices']['sh000300'] if r['date']<=cn['as_of']]
    try:
        quotes=futures_getter(dates[-2])
    except (OSError, ValueError, KeyError, TypeError):
        quotes={}
    return build_observation(cn['prices'],cn['as_of'],read_json(root/'data/margin_balance.json').get('margin',{}),
                             read_json(root/'data/etf_share_history.json'),quotes,sse)
