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
import time
import urllib.error
import urllib.request
import hashlib
import threading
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
DAILY_TODAY_URL = BASE + 'line/' + KEY + '/01/today.js'
MINUTE_URL = BASE + 'line/' + KEY + '/61/{year}.js'
YI = Decimal('100000000')
TIMES = [f'{m//60:02}{m%60:02}' for a,b in [(570,690),(781,900)] for m in range(a,b+1)]
FIVE_TIMES = [t for t in TIMES if int(t[2:]) % 5 == 0]
LOG_LOCK = threading.Lock()


def emit_log(record):
    # One JSON object per line even when the three source requests finish together.
    with LOG_LOCK:print(json.dumps(record,ensure_ascii=False),flush=True)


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


def parse_closed_daily_today(raw, now):
    doc=decode(raw)
    if set(doc)!={KEY}:raise ValueError('wrong daily quote identity')
    row=doc[KEY];identity(row)
    date=iso(row['1']);tick=str(row.get('dt',''))
    if (now.hour<15 or date!=now.date().isoformat() or row.get('open') not in (0,'0')
            or not re.fullmatch(r'(?:[01]\d|2[0-3])[0-5]\d',tick) or tick<'1500'
            or tick>now.strftime('%H%M')):
        raise ValueError('same-day daily quote not closed')
    amount=number(row['19'])
    if amount<=0:raise ValueError('non-positive closed daily turnover')
    return date,{'amount_yi':float(amount/YI),'source_url':DAILY_TODAY_URL}


def series(date, rows, source, daily=None, *, allow_pending=False):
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
    if complete and daily is None and (not allow_pending or number(ordered[-1][1])<=0):
        raise ValueError('complete minute lacks same-day daily amount: '+date)
    if complete and daily is not None and abs(total/YI-Decimal(str(daily['amount_yi'])))>Decimal('.05'):
        raise ValueError('native minute total differs from same-universe daily amount: '+date+
                         ' minute_yi='+str(total/YI)+' daily_yi='+str(daily['amount_yi'])+
                         ' difference_yi='+str(total/YI-Decimal(str(daily['amount_yi']))))
    return {'date':date,'t':ticks,'a':amounts,'cumulative_yi':cumulative,'five_t':five,'five_cumulative_yi':five_c,
            'amount_yi':float(total/YI),'complete':complete,'source_url':source,'interval_minutes':1,'display_interval_minutes':5,'interpolated':False,
            **({'pending_close':True} if complete and daily is None else {})}


def parse_time(raw, now, daily, url=TIME_URL, *, allow_pending=False):
    root=decode(raw)
    if set(root)!={KEY}: raise ValueError('wrong quote identity')
    doc=root[KEY];identity(doc);date=iso(doc['date'])
    if date!=now.date().isoformat():raise ValueError('minute source date '+date+' != expected '+now.date().isoformat())
    rows={}
    for line in doc.get('data','').split(';'):
        if not line:continue
        row=line.split(',')
        if len(row)<3 or row[0] in rows:raise ValueError('duplicate or invalid minute')
        if row[0] not in TIMES:raise ValueError('outside market session')
        rows[row[0]]=number(row[2])
    result=series(date,rows,url,daily.get(date),allow_pending=allow_pending and now.hour>=15)
    # Source may still serve an earlier same-day snapshot; never relabel it fresh.
    minute=dt.datetime.strptime(result['t'][-1],'%H%M').time()
    observed=dt.datetime.combine(now.date(),minute,tzinfo=TZ)
    local_minute=now.hour*60+now.minute
    if (570<=local_minute<=695 or 781<=local_minute<=905) and not -120<=(now-observed).total_seconds()<=660:
        raise ValueError('same-day market quote stale')
    if now.hour>=15 and not result['complete']:raise ValueError('incomplete closed market quote: '+date+' last='+result['t'][-1]+' points='+str(len(result['t']))+'/241')
    result['observed_at']=observed.isoformat()
    return result


def parse_minute_history(raw, now, daily, url, diagnostics=None):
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
        try:
            if date not in daily:raise ValueError('same-day daily amount missing')
            if sorted(rows)!=TIMES:raise ValueError('incomplete native history: '+str(len(rows))+'/241')
            out[date]=series(date,rows,url,daily[date])
        except ValueError as exc:
            if diagnostics is not None:diagnostics.append('history '+date+': '+str(exc))
    return out


def empty():
    return {'schema':SCHEMA,'code':CODE,'name':NAME,'unit':'亿元','daily':{},'minutes':{},'latest':None,'net_buy_yi':None,'prediction_yi':None}


def validate(doc, strict_dates=()):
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
        if row['complete'] and date in strict_dates:
            if date not in doc['daily']:raise ValueError('complete minute lacks same-day daily amount: '+date)
            if abs(total-number(doc['daily'][date]['amount_yi']))>Decimal('.05'):
                raise ValueError('stored complete minute differs from daily amount: '+date)
    latest=doc.get('latest')
    if latest and latest not in doc['minutes']:raise ValueError('latest not stored')
    return doc


def integrity_state(doc, date):
    """Minute completeness and independent daily reconciliation are separate facts."""
    row=doc['minutes'].get(date)
    if not row:return 'missing_minutes'
    if not row['complete']:return 'intraday_partial'
    daily=doc['daily'].get(date)
    if daily is None:return 'pending_daily'
    return 'verified' if abs(number(row['amount_yi'])-number(daily['amount_yi']))<=Decimal('.05') else 'daily_mismatch'


def recent_gaps(doc, now, count=20):
    """Audit the exact recent-day window; intraday partials are not closed failures."""
    day=now.astimezone(TZ).date().isoformat()
    dates=sorted(d for d in doc['daily'] if d<day or d==day and now.hour>=15)[-count:]
    gaps=[]
    for date in dates:
        row=doc['minutes'].get(date)
        if not row:gaps.append({'date':date,'reason':'missing','points':0,'last':None})
        elif not row['complete']:gaps.append({'date':date,'reason':'incomplete','points':len(row['t']),'last':row['t'][-1]})
        elif abs(number(row['amount_yi'])-number(doc['daily'][date]['amount_yi']))>Decimal('.05'):
            gaps.append({'date':date,'reason':'daily_mismatch','points':len(row['t']),'last':row['t'][-1]})
    latest=doc.get('latest')
    if latest and (latest<day or latest==day and now.hour>=15) and latest not in dates:
        row=doc['minutes'][latest]
        state=integrity_state(doc,latest)
        if state!='verified':gaps.append({'date':latest,'reason':state,'points':len(row['t']),'last':row['t'][-1]})
    return gaps


def accept_recovery(out, date, row):
    """Fill only missing/partial days; never revise an existing native prefix."""
    prior=out['minutes'].get(date)
    pending=bool(prior and prior.get('pending_close') is True and row['complete']
                 and not row.get('pending_close') and date in out['daily'])
    if prior and prior['complete'] and not pending:return False
    # Only the unaudited closing auction may finalize; earlier native points are immutable.
    prefix=len(prior['t'])-int(pending) if prior else 0
    if prior and (row['t'][:prefix]!=prior['t'][:prefix] or any(
            abs(number(a)-number(b))>Decimal('.00000001') for a,b in zip(prior['a'][:prefix],row['a']))):
        raise ValueError('historical prefix differs from stored observation: '+date)
    out['minutes'][date]=row
    return True


def repair_close_zero(out, date, row, source_sha256):
    """Explicit repair only: prove all native minutes except an unfinalized close agree."""
    prior=out['minutes'].get(date)
    daily=out['daily'].get(date)
    if not prior or not prior['complete'] or not row['complete'] or not daily:
        raise ValueError('close repair requires both complete series and same-day daily amount')
    validate({**out,'minutes':{date:row},'latest':date},strict_dates=[date])
    if prior['t']!=TIMES or row['t']!=TIMES or number(prior['a'][-1])!=0 or number(row['a'][-1])<=0:
        raise ValueError('not an unfinalized zero close')
    if any(abs(number(a)-number(b))>Decimal('.00000001') for a,b in zip(prior['a'][:-1],row['a'][:-1])):
        raise ValueError('non-close native minutes differ; manual review required')
    missing=number(daily['amount_yi'])-number(prior['amount_yi'])
    if abs(missing-number(row['a'][-1]))>Decimal('.05'):
        raise ValueError('close amount does not explain daily discrepancy')
    repaired=copy.deepcopy(row)
    repaired['observed_at']=date+'T15:00:00+08:00'
    repaired['recovered_at']=dt.datetime.now(TZ).isoformat()
    repaired['source_sha256']=source_sha256
    repaired['repair']={'reason':'native_close_zero_not_finalized','previous_source_url':prior['source_url'],
                       'previous_amount_yi':prior['amount_yi'],'previous_close_amount_yi':prior['a'][-1],
                       'previous_sha256':hashlib.sha256(json.dumps(prior,sort_keys=True).encode()).hexdigest()}
    out['minutes'][date]=repaired
    return repaired


def audit_log(doc, now, errors, changed):
    row=doc['minutes'].get(doc.get('latest'),{})
    emit_log({'event':'market_turnover_audit','attempt_at':now.isoformat(),
          'state':'degraded' if errors or recent_gaps(doc,now) else 'ok',
          'integrity_state':integrity_state(doc,doc.get('latest')),
          'code':CODE,'data_date':doc.get('latest'),'source_url':row.get('source_url'),
          'source_time':row.get('observed_at'),'last_minute':(row.get('t') or [None])[-1],
          'points':len(row.get('t',[])),'expected_points':241,'complete':row.get('complete'),
          'amount_yi':row.get('amount_yi'),'daily_amount_yi':doc['daily'].get(doc.get('latest'),{}).get('amount_yi'),
          'changed':changed,'errors':errors,
          'recent_closed_gaps':recent_gaps(doc,now)})


def collect(old=None,now=None,fetch=request,backfill=False,*,close_only=False):
    now=(now or dt.datetime.now(TZ)).astimezone(TZ)
    old=validate(old) if old else empty();out=copy.deepcopy(old)
    session_day=now.date().isoformat()
    urls=[DAILY_TODAY_URL,TIME_URL] if close_only else [DAILY_URL,TIME_URL]
    if backfill and not close_only:urls.append(MINUTE_URL.format(year=now.year))
    def get(url):
        for attempt in range(1,3):
            started=time.monotonic()
            try:
                raw=fetch(url)
                emit_log({'event':'market_source','attempt_at':now.isoformat(),'url':url,
                      'attempt':attempt,'elapsed_ms':round((time.monotonic()-started)*1000),
                      'state':'received','chars':len(raw),'sha256':hashlib.sha256(raw.encode()).hexdigest()})
                return url,raw,None
            except Exception as exc:
                reason=type(exc).__name__+((': HTTP '+str(exc.code)) if isinstance(exc,urllib.error.HTTPError) else '')
                emit_log({'event':'market_source','attempt_at':now.isoformat(),'url':url,
                      'attempt':attempt,'elapsed_ms':round((time.monotonic()-started)*1000),
                      'state':'failed','error':reason})
        return url,None,reason
    responses=dict((u,(raw,error)) for u,raw,error in ThreadPoolExecutor(max_workers=3).map(get,urls))
    errors=[]
    if not close_only:
        raw,error=responses[DAILY_URL]
        try:
            if error:raise ValueError(error)
            for date,row in parse_daily(raw,now).items():
                if integrity_state(old,date)!='verified':out['daily'][date]=row
        except Exception as e:errors.append('daily '+DAILY_URL+': '+type(e).__name__+': '+str(e))
    if now.hour>=15 and (session_day not in out['daily'] or close_only):
        url=DAILY_TODAY_URL
        raw,error=responses[url] if close_only else get(url)[1:]
        try:
            if error:raise ValueError(error)
            date,row=parse_closed_daily_today(raw,now)
            if close_only and session_day in old['daily']:
                if abs(number(old['daily'][date]['amount_yi'])-number(row['amount_yi']))>Decimal('.05'):
                    if integrity_state(old,date)=='verified':
                        raise ValueError('daily quote conflicts with preserved daily amount')
                    out['daily'][date]=row
            else:out['daily'][date]=row
        except Exception as e:errors.append('daily '+url+': '+type(e).__name__+': '+str(e))
    if backfill and not close_only:
        url=urls[-1];raw,error=responses[url]
        try:
            if error:raise ValueError(error)
            for date,row in parse_minute_history(raw,now,out['daily'],url,errors).items():
                accept_recovery(out,date,row)
        except Exception as e:errors.append('history '+url+': '+type(e).__name__+': '+str(e))
    raw,error=responses[TIME_URL]
    try:
        if error:raise ValueError(error)
        row=parse_time(raw,now,out['daily'],allow_pending=True)
        date=row['date'];prior=out['minutes'].get(date)
        if prior and len(row['t'])<len(prior['t']):raise ValueError('source regressed')
        if row['complete']:accept_recovery(out,date,row)
        elif not prior or not prior['complete']:out['minutes'][date]=row
        if out.get('latest') is None or date>=out['latest']:out['latest']=date
    except Exception as e:errors.append('minute '+TIME_URL+': '+type(e).__name__+': '+str(e))
    # Only bounded recent gaps after close; reuse the existing runner, never a second timer.
    gaps=recent_gaps(out,now)
    if not backfill and not close_only and now.hour>=15 and gaps:
        years=sorted({int(g['date'][:4]) for g in gaps})
        targets={g['date'] for g in gaps}
        for year in years:
            url=MINUTE_URL.format(year=year);_,raw,error=get(url)
            try:
                if error:raise ValueError(error)
                for date,row in parse_minute_history(raw,now,out['daily'],url,errors).items():
                    if date in targets:accept_recovery(out,date,row)
            except Exception as exc:errors.append('recovery '+url+': '+type(exc).__name__+': '+str(exc))
    if close_only and integrity_state(out,session_day)=='daily_mismatch':
        # A provisional daily response must not lock an unverified minute row in mismatch.
        if session_day not in old['daily']:out['daily'].pop(session_day,None)
    if close_only and errors and not out['minutes'].get(session_day,{}).get('complete'):
        out['daily']=copy.deepcopy(old['daily'])
    remaining=recent_gaps(out,now)
    if remaining:errors.append('closed minute gaps: '+json.dumps(remaining,ensure_ascii=False))
    out['daily']=dict(sorted(out['daily'].items()));out['minutes']=dict(sorted(out['minutes'].items()))
    # Status timestamps are attempts, not refreshed source time; no new commit just for them.
    changed=out!=old
    if changed:
        out['collected_at']=now.isoformat();out['collection_errors']=errors
    updated_dates=[date for date,row in out['minutes'].items() if row['complete']
                   and date in out['daily'] and row!=old['minutes'].get(date)]
    validate(out,strict_dates=updated_dates)
    audit_log(out,now,errors,changed)
    return out,errors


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
