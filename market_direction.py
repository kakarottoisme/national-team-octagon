"""Full Shanghai/Shenzhen/Beijing A-share active-direction estimate, not L2 money flow."""
from __future__ import annotations
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json,re,time,urllib.request
from pathlib import Path
from market_calendar import TZ,is_trading_day
from backend_io import write_json_atomic

ROOT=Path(__file__).resolve().parent
SCHEMA='all-a-direction-estimate-1'
SUMMARY_SCHEMA='all-a-direction-summary-1'
SUMMARY_PATH='data/market_direction_summary.json'
DISPLAY_FIELDS=('date','reference_time','phase','estimated_net_yi','covered','expected','complete')
COUNT_URL='https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeStockCount?node=hs_a'
LIST_URL='https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData?node=hs_a&num=100&sort=symbol&asc=1&symbol=&_s_r_a=page&page='
QUOTE_URL='https://qt.gtimg.cn/q='
CODE=re.compile(r'(?:sh6|sz[03]|bj[489])\d{5}')


def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Referer':'https://finance.qq.com/' if url.startswith(QUOTE_URL) else 'https://finance.sina.com.cn/'})
    with urllib.request.urlopen(req,timeout=10) as response:
        return response.read().decode('gb18030' if url.startswith(QUOTE_URL) else 'utf-8')


def dec(raw):
    x=Decimal(str(raw))
    if not x.is_finite() or x<0:raise ValueError('invalid unsigned quote number')
    return x


def catalogue(get=fetch):
    start=time.perf_counter();expected=int(json.loads(get(COUNT_URL)))
    if not 4000<=expected<=10000:raise ValueError('unexpected market-list count')
    pages=(expected+99)//100
    with ThreadPoolExecutor(max_workers=4) as pool:
        blocks=list(pool.map(lambda i:json.loads(get(LIST_URL+str(i))),range(1,pages+1)))
    rows=[r for block in blocks for r in block]
    codes=[r['symbol'] for r in rows]
    if len(codes)!=expected or len(set(codes))!=expected or any(not CODE.fullmatch(c) for c in codes):raise ValueError('incomplete/duplicate/non-A market catalogue')
    if int(json.loads(get(COUNT_URL)))!=expected:raise ValueError('catalogue changed during pagination')
    if not all(any(c.startswith(m) for c in codes) for m in ['sh','sz','bj']):raise ValueError('missing exchange')
    return rows,round(time.perf_counter()-start,3)


def quote_rows(raw):
    return {c:s.split('~') for c,s in re.findall(r'v_([a-z0-9]+)="([^"]*)"',raw)}


def parse_quote(code,f,now,listed=None):
    if len(f)<38 or f[2]!=code[2:]:raise ValueError('missing/wrong stock quote')
    outer,inner,volume,amount=dec(f[7]),dec(f[8]),dec(f[6]),dec(f[37])*Decimal(10000)
    if outer+inner>volume*Decimal('1.001')+Decimal(1):raise ValueError('direction volume exceeds total volume')
    stamp=dt.datetime.strptime(f[30],'%Y%m%d%H%M%S').replace(tzinfo=TZ)
    # Suspended/no-trade stocks are zero only with an independently same-run zero catalogue.
    certified_zero=volume==amount==outer==inner==0 and listed is not None and dec(listed.get('volume',-1))==dec(listed.get('amount',-1))==0
    if stamp.date()!=now.date() and not certified_zero:raise ValueError('old stock date')
    minute=now.hour*60+now.minute
    if (570<=minute<=690 or 780<=minute<=905) and not certified_zero and not -120<=(now-stamp).total_seconds()<=660:raise ValueError('stale stock quote')
    if stamp>now+dt.timedelta(seconds=120):raise ValueError('future stock quote')
    if amount==0 and volume==0:net=Decimal(0)
    elif outer+inner>0:net=amount*(outer-inner)/(outer+inner)
    else:raise ValueError('no direction volume for traded stock')
    # Per-stock input retained for independent reproducibility; never sum shares across stocks.
    return {'amount_yuan':float(amount),'outer':float(outer),'inner':float(inner),'volume':float(volume),
            'source_time':stamp.isoformat(),'estimated_net_yuan':float(net),'certified_zero':certified_zero}


def estimate(rows,quotes,now,reference_amount=None):
    inputs={};missing={};total=Decimal(0);covered_amount=Decimal(0)
    for listed in rows:
        code=listed['symbol']
        try:
            r=parse_quote(code,quotes.get(code,[]),now,listed);inputs[code]=r
            a=dec(r['amount_yuan']);o=dec(r['outer']);i=dec(r['inner'])
            total+=a*(o-i)/(o+i) if o+i>0 else Decimal(0);covered_amount+=a
        except Exception as e:missing[code]=str(e)
    expected=len(rows);covered=len(inputs)
    if covered==0:raise ValueError('no current usable direction quotes')
    ref=Decimal(str(reference_amount)) if reference_amount is not None else None
    amount_yi=covered_amount/Decimal(10**8)
    difference=float((amount_yi/ref-1)*100) if ref is not None and ref>0 else None
    # Catalogued A shares are independently gathered, not asserted to be the exact proprietary
    # 883957 constituents. A material scope mismatch is rejected; missing never extrapolated.
    if covered==expected and difference is not None and abs(difference)>1:raise ValueError('market turnover reconciliation differs by over 1%')
    actual_times=[dt.datetime.fromisoformat(x['source_time']) for x in inputs.values() if not x['certified_zero']]
    reference_time=min(actual_times) if actual_times else now
    return {'date':now.date().isoformat(),'reference_time':reference_time.isoformat(),'collected_at':now.isoformat(),
            'source_time_min':min(actual_times).isoformat() if actual_times else None,'source_time_max':max(actual_times).isoformat() if actual_times else None,'phase':'close' if now.hour>=15 else 'intraday',
            'estimated_net_yi':float(total/Decimal(10**8)),'covered':covered,'expected':expected,'complete':covered==expected,
            'covered_amount_yi':float(amount_yi),'ths_reference_amount_yi':float(ref) if ref is not None else None,'amount_difference_pct':difference,
            'universe':'Sina hs_a Shanghai/Shenzhen/Beijing listed A shares','universe_source':COUNT_URL,'quote_source':QUOTE_URL,
            'scope_note':'Not a verified proprietary 883957 constituent list; broad A-share direction estimate',
            'missing':missing,'inputs':inputs,'formula':'sum(stock_amount*(outer-inner)/(outer+inner)); no cross-stock share aggregation',
            'is_actual_trade_direction_amount':False}


def collect(old=None,now=None,get=fetch,reference_amount=None):
    now=(now or dt.datetime.now(TZ)).astimezone(TZ)
    if not is_trading_day(now.date()):return old or empty(),None
    start=time.perf_counter();rows,list_seconds=catalogue(get)
    codes=[r['symbol'] for r in rows];batches=[codes[i:i+100] for i in range(0,len(codes),100)]
    def run(batch):
        try:return quote_rows(get(QUOTE_URL+','.join(batch)))
        except Exception:return {}
    quotes={}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for block in pool.map(run,batches):quotes.update(block)
    result=estimate(rows,quotes,now,reference_amount)
    result['timing']={'catalogue_seconds':list_seconds,'total_seconds':round(time.perf_counter()-start,3),'quote_batches':len(batches),'concurrency':4}
    out=json.loads(json.dumps(old)) if old else empty()
    if out.get('schema')!=SCHEMA:raise ValueError('wrong prior direction version')
    day=result['date'];previous=out['days'].get(day)
    # Incomplete refresh never replaces a complete quote set; identical results do not change time.
    if previous and previous['complete'] and not result['complete']:return out,result
    semantic=lambda r:{k:v for k,v in r.items() if k not in ['collected_at','timing','inputs']}
    if previous and semantic(previous)==semantic(result):return out,result
    out['days'][day]=result;out['latest']=max(out['days']);validate(out)
    return out,result


def empty():return {'schema':SCHEMA,'latest':None,'days':{}}


def validate(doc):
    if doc.get('schema')!=SCHEMA:raise ValueError('direction schema invalid')
    for day,row in doc.get('days',{}).items():
        if row['date']!=day or row.get('is_actual_trade_direction_amount') is not False:raise ValueError('direction mislabeled')
        if row['covered']!=len(row['inputs']) or row['expected']!=row['covered']+len(row['missing']) or row['complete']!=(row['covered']==row['expected']):raise ValueError('direction coverage invalid')
        total=Decimal(0)
        for code,x in row['inputs'].items():
            if not CODE.fullmatch(code):raise ValueError('non-A input')
            a,o,i=dec(x['amount_yuan']),dec(x['outer']),dec(x['inner'])
            total+=a*(o-i)/(o+i) if o+i>0 else Decimal(0)
        if abs(total/Decimal(10**8)-Decimal(str(row['estimated_net_yi'])))>Decimal('.000001'):raise ValueError('direction sum invalid')
    if doc.get('latest') and doc['latest']!=max(doc['days']):raise ValueError('latest day invalid')
    return doc


def display_summary(doc):
    # Project validated data verbatim; never recalculate or round the estimate here.
    return {'schema': SUMMARY_SCHEMA, 'latest': doc['latest'], 'days': {
        day: {key: row[key] for key in DISPLAY_FIELDS}
        for day, row in sorted(doc['days'].items())
    }}


def close_reference(doc,now):
    if now.hour<15:return None
    day=now.date().isoformat();row=doc.get('minutes',{}).get(day,{})
    if row.get('complete') and row.get('date')==day and row.get('amount_yi',0)>0:return row['amount_yi']
    # The two collectors run in parallel; the previous on-disk minute is often still intraday.
    # Reconcile only against an actual same-day close, never the smaller cached partial amount.
    from market_turnover import DAILY_URL,parse_daily,request
    daily=doc.get('daily',{}).get(day) or parse_daily(request(DAILY_URL),now).get(day)
    if not daily or daily.get('amount_yi',0)<=0:raise ValueError('same-day completed all-A amount not published')
    return daily['amount_yi']


def candidate(root=ROOT,now=None):
    now=now or dt.datetime.now(TZ)
    p=root/'data/market_direction.json';old=json.loads(p.read_text()) if p.exists() else None
    refdoc=json.loads((root/'data/market_turnover.json').read_text())
    return collect(old,now=now,reference_amount=close_reference(refdoc,now))[0]


def main():
    doc=candidate();path=ROOT/'data/market_direction.json'
    old=json.loads(path.read_text()) if path.exists() else None
    if doc!=old:write_json_atomic(path,doc,ensure_ascii=False,separators=(',',':'))
    summary=display_summary(validate(doc));target=ROOT/SUMMARY_PATH
    if not target.exists() or json.loads(target.read_text())!=summary:
        write_json_atomic(target,summary,ensure_ascii=False,separators=(',',':'))
    r=doc['days'].get(doc['latest'],{})
    print(json.dumps({k:r.get(k) for k in ['date','estimated_net_yi','covered','expected','complete','covered_amount_yi','amount_difference_pct','timing']},ensure_ascii=False))

if __name__=='__main__':main()
