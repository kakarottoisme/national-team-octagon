"""THS 883957 turnover only. No substitute index, synthetic history or trading inputs."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import datetime as dt
from decimal import Decimal
import json
from pathlib import Path
import re
import urllib.request
from zoneinfo import ZoneInfo
from backend_io import write_json_atomic

ROOT = Path(__file__).resolve().parent
TZ = ZoneInfo('Asia/Shanghai')
CODE = '883957'
KEY = 'bk_' + CODE
NAME = '同花顺全A(沪深京)'
SCHEMA = 'ths-all-a-turnover-1'
BASE = 'https://d.10jqka.com.cn/v6/'
TIME_URL = BASE + 'time/' + KEY + '/today.js'
DAILY_URL = BASE + 'line/' + KEY + '/01/last.js'
MINUTE_URL = BASE + 'line/' + KEY + '/61/{year}.js'
YI = Decimal('100000000')
TIMES = [f'{m//60:02}{m%60:02}' for a,b in [(570,690),(781,900)] for m in range(a,b+1)]
FIVE_TIMES = [t for t in TIMES if int(t[2:]) % 5 == 0]


def request(url):
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0', 'Referer':'https://q.10jqka.com.cn/', 'Cache-Control':'no-cache'})
    with urllib.request.urlopen(req, timeout=12) as response:
        return response.read().decode('gb18030')


def decode(raw):
    # JSONP is data, never evaluate Javascript or copy an authorization cookie.
    match = re.fullmatch(r'\s*[A-Za-z0-9_]+\((.*)\)\s*;?\s*', raw, re.S)
    if not match: raise ValueError('invalid JSONP response')
    return json.loads(match.group(1))


def number(raw):
    value = Decimal(str(raw))
    if not value.is_finite() or value < 0: raise ValueError('invalid turnover')
    return value


def iso(raw):
    return dt.datetime.strptime(str(raw), '%Y%m%d').date().isoformat()


def identity(doc):
    if doc.get('name') != NAME: raise ValueError('not the confirmed THS 883957 universe')


def parse_daily(raw, now, url=DAILY_URL):
    doc=decode(raw);identity(doc);out={}
    for line in doc.get('data','').split(';'):
        if not line: continue
        row=line.split(',');date=iso(row[0])
        if len(row)<7: raise ValueError('daily fields missing')
        if date>now.date().isoformat() or date==now.date().isoformat() and now.hour<15: continue
        out[date]={'amount_yi':float(number(row[6])/YI),'source_url':url}
    if not out: raise ValueError('no completed daily turnover')
    return out


def series(date, rows, source, daily=None):
    """Only contiguous native 1-minute amounts can form cumulative 5-minute points."""
    ordered=sorted(rows.items());ticks=[t for t,_ in ordered]
    # 13:00 is absent in the provider's native 241-point session, not a fabricated zero.
    if not ticks or ticks != TIMES[:len(ticks)]: raise ValueError('minute gap or invalid session')
    total=Decimal(0);cumulative=[];amounts=[];five=[];five_c=[]
    for tick,value in ordered:
        value=number(value);total+=value
        amounts.append(float(value/YI));cumulative.append(float(total/YI))
        if tick in FIVE_TIMES:five.append(tick);five_c.append(float(total/YI))
    complete=ticks==TIMES
    if complete and daily is not None and abs(total/YI-Decimal(str(daily['amount_yi'])))>Decimal('.05'):
        raise ValueError('native minute total differs from same-universe daily amount')
    return {'date':date,'t':ticks,'a':amounts,'cumulative_yi':cumulative,'five_t':five,'five_cumulative_yi':five_c,
            'amount_yi':float(total/YI),'complete':complete,'source_url':source,'interval_minutes':1,'display_interval_minutes':5,'interpolated':False}


def parse_time(raw, now, daily, url=TIME_URL):
    root=decode(raw)
    if set(root)!={KEY}: raise ValueError('wrong quote identity')
    doc=root[KEY];identity(doc);date=iso(doc['date'])
    if date!=now.date().isoformat():raise ValueError('minute source is not current trading date')
    rows={}
    for line in doc.get('data','').split(';'):
        if not line:continue
        row=line.split(',')
        if len(row)<3 or row[0] in rows:raise ValueError('duplicate or invalid minute')
        if row[0] not in TIMES:raise ValueError('outside market session')
        rows[row[0]]=number(row[2])
    result=series(date,rows,url,daily.get(date))
    # Source may still serve an earlier same-day snapshot; never relabel it fresh.
    minute=dt.datetime.strptime(result['t'][-1],'%H%M').time()
    observed=dt.datetime.combine(now.date(),minute,tzinfo=TZ)
    local_minute=now.hour*60+now.minute
    if (570<=local_minute<=695 or 781<=local_minute<=905) and not -120<=(now-observed).total_seconds()<=660:
        raise ValueError('same-day market quote stale')
    if now.hour>=15 and not result['complete']:raise ValueError('incomplete closed market quote')
    result['observed_at']=observed.isoformat()
    return result


def parse_minute_history(raw, now, daily, url):
    doc=decode(raw)
    if not re.match(r'\s*quotebridge_v6_line_bk_883957_61_\d{4}\(',raw):raise ValueError('wrong minute-history identity')
    if 'name' in doc:identity(doc)
    groups={}
    for line in doc.get('data','').split(';'):
        if not line:continue
        row=line.split(',')
        if len(row)<7 or len(row[0])!=12:raise ValueError('minute K fields missing')
        date,tick=iso(row[0][:8]),row[0][8:]
        group=groups.setdefault(date,{})
        if tick in group:raise ValueError('duplicate history minute')
        group[tick]=number(row[6])
    out={}
    for date,rows in groups.items():
        if date not in daily or sorted(rows)!=TIMES:continue
        try:out[date]=series(date,rows,url,daily[date])
        except ValueError:continue  # Never append mismatched/partial history as a complete day.
    return out


def empty():
    return {'schema':SCHEMA,'code':CODE,'name':NAME,'unit':'亿元','daily':{},'minutes':{},'latest':None,'net_buy_yi':None,'prediction_yi':None}


def validate(doc):
    if doc.get('schema')!=SCHEMA or doc.get('code')!=CODE or doc.get('name')!=NAME:raise ValueError('market package version/identity mismatch')
    for date,row in doc.get('daily',{}).items():
        dt.date.fromisoformat(date);number(row['amount_yi'])
    for date,row in doc.get('minutes',{}).items():
        if row.get('date')!=date or row.get('interpolated') is not False:raise ValueError('invalid stored minute identity')
        ticks=row.get('t',[]);amounts=row.get('a',[])
        if not ticks or ticks!=TIMES[:len(ticks)] or len(amounts)!=len(ticks):raise ValueError('stored minute gap')
        if row.get('complete')!=(ticks==TIMES):raise ValueError('false completeness')
        total=sum((number(v) for v in amounts),Decimal(0))
        if abs(total-Decimal(str(row['amount_yi'])))>Decimal('.00001'):raise ValueError('stored amount mismatch')
        if len(row.get('cumulative_yi',[]))!=len(ticks):raise ValueError('stored cumulative misalignment')
        running=Decimal(0)
        for a,c in zip(amounts,row['cumulative_yi']):
            running+=number(a)
            if abs(running-number(c))>Decimal('.00001'):raise ValueError('stored cumulative mismatch')
        if row['five_t']!=[t for t in ticks if t in FIVE_TIMES] or row['five_cumulative_yi']!=[c for t,c in zip(ticks,row['cumulative_yi']) if t in FIVE_TIMES]:raise ValueError('stored 5-minute mismatch')
    latest=doc.get('latest')
    if latest and latest not in doc['minutes']:raise ValueError('latest not stored')
    return doc


def collect(old=None,now=None,fetch=request,backfill=False):
    now=(now or dt.datetime.now(TZ)).astimezone(TZ)
    old=validate(old) if old else empty();out=copy.deepcopy(old)
    urls=[DAILY_URL,TIME_URL]
    if backfill:urls.append(MINUTE_URL.format(year=now.year))
    def get(url):
        try:return url,fetch(url),None
        except Exception as e:return url,None,type(e).__name__
    responses=dict((u,(raw,error)) for u,raw,error in ThreadPoolExecutor(max_workers=3).map(get,urls))
    errors=[];new_daily={}
    raw,error=responses[DAILY_URL]
    try:
        if error:raise ValueError(error)
        new_daily=parse_daily(raw,now);out['daily'].update(new_daily)
    except Exception as e:errors.append('daily: '+type(e).__name__)
    if backfill:
        url=urls[-1];raw,error=responses[url]
        try:
            if error:raise ValueError(error)
            for date,row in parse_minute_history(raw,now,out['daily'],url).items():
                # Old complete native observations are retained; no silent revisions.
                if date not in out['minutes'] or not out['minutes'][date]['complete']:out['minutes'][date]=row
        except Exception as e:errors.append('history: '+type(e).__name__)
    raw,error=responses[TIME_URL]
    try:
        if error:raise ValueError(error)
        row=parse_time(raw,now,out['daily'])
        date=row['date'];prior=out['minutes'].get(date)
        if prior and prior['complete'] and prior['t']!=row['t']:raise ValueError('complete day cannot become partial')
        if prior and len(row['t'])<len(prior['t']):raise ValueError('source regressed')
        if not prior or not prior['complete']:out['minutes'][date]=row
        if out.get('latest') is None or date>=out['latest']:out['latest']=date
    except Exception as e:errors.append('minute: '+type(e).__name__)
    out['daily']=dict(sorted(out['daily'].items()));out['minutes']=dict(sorted(out['minutes'].items()))
    # Status timestamps are attempts, not refreshed source time; no new commit just for them.
    changed=out!=old
    if changed:
        out['collected_at']=now.isoformat();out['collection_errors']=errors
    return validate(out),errors


def read_existing(root=ROOT):
    path=root/'data/market_turnover.json'
    return json.loads(path.read_text()) if path.exists() else empty()


def candidate(root=ROOT,now=None):
    # The same existing 5-minute writer owns this file; no second timer.
    old=read_existing(root)
    return collect(old,now=now)[0]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--backfill',action='store_true');p.add_argument('--output',type=Path,default=ROOT/'data/market_turnover.json')
    args=p.parse_args();old=json.loads(args.output.read_text()) if args.output.exists() else None
    doc,errors=collect(old,backfill=args.backfill)
    if doc==old:print(json.dumps({'changed':False,'errors':errors}));return 0
    if not doc['daily'] and not doc['minutes']:raise ValueError('no valid same-universe market data')
    write_json_atomic(args.output,doc,ensure_ascii=False,separators=(',',':'))
    latest=doc['minutes'].get(doc['latest'],{})
    print(json.dumps({'changed':True,'daily_days':len(doc['daily']),'minute_days':len(doc['minutes']),'latest':doc['latest'],'amount_yi':latest.get('amount_yi'),'complete':latest.get('complete'),'errors':errors},ensure_ascii=False))
    return 0

if __name__=='__main__':raise SystemExit(main())
