"""Offline historical ETF minute recovery from saved, dated public responses.

No SDK, account, network, scheduler or live writes. The THS 241-point session is
explicit and must not weaken the current Tencent 242-point archive validator.
"""
from pathlib import Path
import argparse
import copy
import datetime as dt
import hashlib
import json
import math
from zoneinfo import ZoneInfo
from backend_common import ETF_GROUPS, large_minute_summary
from backend_io import write_json_atomic, write_text_atomic
from etf_groups import aggregate

CONTRACT = 'ths-etf-minute-241-v1'
SOURCE = 'ths_historical_min_snapshot'
SOURCE_DOC = 'https://pypi.org/project/thsdk/'
TZ = ZoneInfo('Asia/Shanghai')
TIMES = [f'{t//60:02d}{t%60:02d}' for a,b in ((570,690),(781,900)) for t in range(a,b+1)]
CODES = [c for _,group in ETF_GROUPS for c in group]


def number(v, positive=False):
    return type(v) in (int,float) and math.isfinite(v) and (v>0 if positive else v>=0)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def dated_daily(path):
    doc=json.loads(path.read_bytes());rows=doc['data']
    if doc.get('error') or not isinstance(rows,list):raise ValueError('invalid saved daily response')
    result={}
    for row in rows:
        date=str(row['时间'])[:10]
        dt.date.fromisoformat(date)
        if date in result or not number(row.get('收盘价'),True) or not number(row.get('总金额')):
            raise ValueError('invalid or duplicate daily row')
        result[date]=row
    return result


def parse_leg(raw, date, code, daily, meta, old_pre=None):
    """Strict native date/session and cumulative-yuan difference, not 5m splitting."""
    rows=json.loads(raw)
    native=('USHJ' if code.startswith('sh') else 'USZJ')+code[2:]
    if meta.get('date')!=date or meta.get('code')!=code or meta.get('native_code')!=native or meta.get('sha256')!=digest(raw):
        raise ValueError(code+': raw identity/SHA mismatch')
    collected=dt.datetime.fromisoformat(meta['collected_at'])
    if collected.tzinfo is None:raise ValueError(code+': collection time has no timezone')
    times=[];prices=[];amounts=[];volumes=[];sentinels=[];previous=0
    if not isinstance(rows,list) or len(rows)!=len(TIMES):raise ValueError(code+': incomplete source session')
    for i,row in enumerate(rows):
        stamp=dt.datetime.fromtimestamp(row['时间'],TZ)
        if stamp.date().isoformat()!=date or stamp.second:raise ValueError(code+': wrong dated minute')
        times.append(stamp.strftime('%H%M'))
        if not number(row.get('价格'),True):raise ValueError(code+': invalid price')
        prices.append(row['价格'])
        volume=row.get('成交量');outer=row.get('外盘成交量');inner=row.get('内盘成交量');value=row.get('总金额')
        if not number(volume) or volume==4294967295:raise ValueError(code+': missing cumulative volume')
        # Source missing-amount sentinel may mean no trades before the first trade.
        # Only explicit zero cumulative volume AND both direction volumes prove zero.
        # Any other sentinel, including a traded point, is invalid (never clipped).
        if value==4294967295 and volume==0 and outer==0 and inner==0 and previous==0:
            sentinels.append(times[-1]);value=0
        if not number(value) or value==4294967295 or value<previous:
            raise ValueError(code+': missing/decreasing cumulative amount')
        amounts.append(round((value-previous)/1e8,4));previous=value;volumes.append(volume)
    if times!=TIMES or volumes!=sorted(volumes):raise ValueError(code+': unordered/incomplete native minutes')
    current=daily.get(date);prior_dates=sorted(d for d in daily if d<date)
    if not current or not prior_dates:raise ValueError(code+': missing current/prior daily baseline')
    if current['总金额']!=previous or abs(current['收盘价']-prices[-1])>1e-9:
        raise ValueError(code+': minute/daily amount or close mismatch')
    prior=prior_dates[-1];pre=old_pre if number(old_pre,True) else daily[prior]['收盘价']
    last=rows[-1];outer=last.get('外盘成交量');inner=last.get('内盘成交量')
    net=None
    if all(number(v) and v!=4294967295 for v in (outer,inner)) and 0<outer+inner<=volumes[-1]:
        net=round((outer-inner)/(outer+inner)*round(previous/1e8,4),3)
    return {'date':date,'t':times,'p':prices,'a':amounts,'pre':pre,'amt':round(previous/1e8,4),
            'net_buy':net,'ob':outer,'os':inner,'px':prices[-1],
            'interval_minutes':1,'interpolated':False,'source':SOURCE,'session_contract':CONTRACT,
            'source_url':SOURCE_DOC,'raw_sha256':digest(raw),'collected_at':meta['collected_at'],
            'pre_date':prior,'pre_source':'preserved_archive' if number(old_pre,True) else 'same_source_unadjusted_daily_close',
            'daily_amount_yuan':previous,'proven_no_trade_amount_sentinels':sentinels}


def valid_packet(packet,date):
    """Named historical contract; unmarked 241 points must remain invalid."""
    if packet.get('date')!=date or packet.get('group_version')!='etf-groups-v1' or packet.get('session_contract')!=CONTRACT:
        return False
    legs=packet.get('members',{});groups=packet.get('etfs',{})
    if set(legs)!=set(CODES) or set(groups)!={g[0] for _,g in ETF_GROUPS}:return False
    for code,row in legs.items():
        if row.get('date')!=date or row.get('session_contract')!=CONTRACT or row.get('source')!=SOURCE or row.get('interval_minutes')!=1 or row.get('interpolated') is not False:return False
        if row.get('t')!=TIMES or not number(row.get('pre'),True):return False
        if not all(isinstance(row.get(k),list) and len(row[k])==len(TIMES) for k in ('p','a')):return False
        if not all(number(v,True) for v in row['p']) or not all(number(v) for v in row['a']):return False
        if not isinstance(row.get('raw_sha256'),str) or len(row['raw_sha256'])!=64 or any(c not in '0123456789abcdef' for c in row['raw_sha256']):return False
        if not number(row.get('daily_amount_yuan')) or abs(sum(row['a'])-row['daily_amount_yuan']/1e8)>0.013:return False
    for name,codes in ETF_GROUPS:
        row=groups[codes[0]]
        if row.get('session_contract')!=CONTRACT or row.get('source')!=SOURCE:return False
        expected=aggregate(name,codes,legs)
        for key in ('date','t','p','a','pre','amt','net_buy','members','member_amt','interval_minutes','group_version','price_kind','interpolated'):
            if row.get(key)!=expected.get(key):return False
    return True


def same_time_history(date,codes,daily,amount):
    common=set.intersection(*(set(daily[c]) for c in codes))
    prior=sorted(d for d in common if d<date)[-20:]
    if len(prior)!=20:return None
    values=[math.fsum(daily[c][d]['总金额']/1e8 for c in codes) for d in prior]
    if not all(number(v,True) for v in values):return None
    den=math.fsum(values)/20
    return {'dates':prior,'sample_days':20,'den_yi':den,'amount_yi':amount,'ratio':amount/den,
            'source':'same_source_dated_daily_amount','time':'1500'}


def build(root,raw_dir):
    root,raw_dir=Path(root),Path(raw_dir);data=root/'data';history=json.loads((data/'history.json').read_bytes())
    daily={c:dated_daily(raw_dir/'daily'/f'{c}.json') for c in CODES}
    index_daily=dated_daily(raw_dir/'daily/sh000001.json')
    candidates={};reports={};native=[]
    for date,old_summary in sorted(history.items()):
        mp=data/'minutes'/f'{date}.json';old=json.loads(mp.read_bytes()) if mp.exists() else {}
        # Never replace existing native 1m (or already recovered) paths/observations.
        if old.get('etfs') and all(r.get('interval_minutes',1)==1 for r in old['etfs'].values()):native.append(date);continue
        legs={}
        for code in CODES:
            rp=raw_dir/'raw'/f'{date}_{code}.json';meta=json.loads((raw_dir/'meta'/f'{date}_{code}.json').read_bytes())
            legs[code]=parse_leg(rp.read_bytes(),date,code,daily[code],meta,old.get('members',{}).get(code,{}).get('pre') or old.get('etfs',{}).get(code,{}).get('pre'))
        groups={}
        for name,codes in ETF_GROUPS:
            row=aggregate(name,codes,legs);row.update(source=SOURCE,session_contract=CONTRACT)
            row['same_time']=same_time_history(date,codes,daily,row['amt']);groups[codes[0]]=row
        packet={'date':date,'group_version':'etf-groups-v1','session_contract':CONTRACT,'etfs':groups,'members':legs,
                'historical_recovery':{'source':SOURCE,'source_url':SOURCE_DOC,'collected_at':max(r['collected_at'] for r in legs.values()),
                                       'native_points':241,'omitted_source_timestamp':'1300','interpolated':False,
                                       'method':'dated cumulative yuan differences; fixed members; no 5m splitting',
                                       'old_minutes_sha256':digest(mp.read_bytes()) if mp.exists() else None}}
        # Preserve independent real index layer, never interpolate to the new ETF ticks.
        if old.get('index_minutes'):packet['index_minutes']=copy.deepcopy(old['index_minutes'])
        if not valid_packet(packet,date):raise ValueError(date+': historical contract failed')
        summary=copy.deepcopy(old_summary);summary.update(large_minute_summary(groups))
        summary['总成交额']=round(sum(r['amt'] for r in groups.values()),4)
        summary['各组成交额']={name:groups[codes[0]]['amt'] for name,codes in ETF_GROUPS}
        if not number(summary.get('上证收盘'),True):
            before=sorted(d for d in index_daily if d<date)
            if date not in index_daily or not before:raise ValueError(date+': missing independent index daily close')
            current=index_daily[date]['收盘价'];prior=index_daily[before[-1]]['收盘价']
            summary['上证收盘']=current;summary['上证涨跌幅']=round((current/prior-1)*100,2)
        prior_amount=old_summary.get('总成交额');new_amount=summary['总成交额']
        diff=(new_amount/prior_amount-1)*100 if number(prior_amount,True) else None
        # Cross-source totals are comparison evidence, not a reason to rewrite raw prices.
        independent=None
        if diff is not None and abs(diff)>1:
            proof=raw_dir/f'independent-amount-{date}.json'
            if not proof.exists():raise ValueError(date+': old/new daily amount scope differs >1%; independent evidence required')
            independent=json.loads(proof.read_bytes())
            if set(independent)!=set(CODES) or any(independent[c].get('date')!=date or independent[c].get('amount_yuan')!=legs[c]['daily_amount_yuan'] or not independent[c].get('source_url') or not independent[c].get('sha256') for c in CODES):raise ValueError(date+': independent daily proof invalid')
            for c in CODES:
                source_raw=(raw_dir/(c+'-independent-'+date[:4]+'.js')).read_bytes()
                if digest(source_raw)!=independent[c]['sha256']:raise ValueError(date+': independent source SHA mismatch')
        reports[date]={'points':241,'members':22,'old_interval':next(iter(old.get('etfs',{}).values()),{}).get('interval_minutes'),
                       'independent_daily_proof':independent,
                       'old_total_yi':prior_amount,'total_yi':new_amount,'old_total_difference_pct':diff,'large_summary':large_minute_summary(groups),
                       'zero_amount_proofs':{c:r['proven_no_trade_amount_sentinels'] for c,r in legs.items() if r['proven_no_trade_amount_sentinels']},
                       'raw_sha256':{c:r['raw_sha256'] for c,r in legs.items()}}
        candidates[date]=(summary,packet)
    return candidates,{'schema':'etf-minute-recovery-audit-1','recovered_count':len(candidates),'preserved_native_dates':native,'days':reports}


def apply(root,candidates,audit):
    """Explicit manual recovery, immutable full old history/minutes backup and CAS."""
    from archive_index import build as build_index
    root=Path(root);data=root/'data';hp=data/'history.json';ip=data/'archive-index.json'
    old_h=hp.read_bytes();old_i=ip.read_bytes() if ip.exists() else None
    before={d:(data/'minutes'/f'{d}.json').read_bytes() if (data/'minutes'/f'{d}.json').exists() else None for d in candidates}
    archive=data/'archive'/'etf-before-native-1m'
    old_history_path=archive/'history.json';old_index_path=archive/'archive-index.json'
    for p,raw in [(old_history_path,old_h),(old_index_path,old_i)]+[(archive/'minutes'/f'{d}.json',raw) for d,raw in before.items() if raw is not None]:
        if raw is None:continue
        if p.exists() and p.read_bytes()!=raw:raise ValueError('immutable backup collision: '+str(p))
        if not p.exists():write_text_atomic(p,raw.decode('utf-8'))
    if hp.read_bytes()!=old_h or (ip.read_bytes() if ip.exists() else None)!=old_i or any(((data/'minutes'/f'{d}.json').read_bytes() if (data/'minutes'/f'{d}.json').exists() else None)!=raw for d,raw in before.items()):raise ValueError('concurrent history change; stopped')
    new_h=json.loads(old_h);new_h.update({d:s for d,(s,_) in candidates.items()})
    old_a=(data/'etf-minute-recovery-audit.json').read_bytes() if (data/'etf-minute-recovery-audit.json').exists() else None
    index=build_index(data,candidates)
    if index['count'] != len(new_h):raise ValueError('not all historical dates passed archive index validation')
    try:
        for d,(_,p) in candidates.items():write_json_atomic(data/'minutes'/f'{d}.json',p,separators=(',',':'),allow_nan=False)
        write_json_atomic(hp,dict(sorted(new_h.items())),ensure_ascii=False,indent=1,allow_nan=False)
        write_json_atomic(ip,index,ensure_ascii=False,separators=(',',':'),allow_nan=False)
        write_json_atomic(data/'etf-minute-recovery-audit.json',audit,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    except Exception:
        write_text_atomic(hp,old_h.decode('utf-8'))
        if old_i is not None:write_text_atomic(ip,old_i.decode('utf-8'))
        ap=data/'etf-minute-recovery-audit.json'
        if old_a is not None:write_text_atomic(ap,old_a.decode('utf-8'))
        elif ap.exists():ap.unlink()
        for d,raw in before.items():
            p=data/'minutes'/f'{d}.json'
            if raw is not None:write_text_atomic(p,raw.decode('utf-8'))
            elif p.exists():p.unlink()
        raise
    return index


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--raw-dir',type=Path,required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    root=Path(__file__).resolve().parent;candidates,audit=build(root,a.raw_dir)
    if a.apply:index=apply(root,candidates,audit)
    print(json.dumps({'recovered':len(candidates),'preserved_native':audit['preserved_native_dates'],'applied':a.apply,
                      'indexed_dates':index['count'] if a.apply else None},ensure_ascii=False))

if __name__=='__main__':main()
