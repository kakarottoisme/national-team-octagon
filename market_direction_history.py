"""Offline historical active-direction estimate from dated provider daily fields.

Never fetches quotes, authenticates, changes current market_direction.json, or scales
partial samples into the full market. Evidence must be collected separately.
"""
from __future__ import annotations
import argparse
import datetime as dt
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

SCHEMA='all-a-direction-history-1'
CODE=re.compile(r'(?:[036]\d{5}\.(?:SH|SZ)|[489]\d{5}\.BJ)')
YI=Decimal(100000000)
FORMULA='sum(stock_amount*(outer-inner)/(outer+inner)); no cross-stock share aggregation; no extrapolation'


def unsigned(raw):
    if raw is None or raw=='' or isinstance(raw,bool):raise ValueError('missing value')
    value=Decimal(str(raw))
    if not value.is_finite() or value<0:raise ValueError('invalid nonnegative number')
    return value


def summarize(day,rows,meta,reference):
    date=dt.date.fromisoformat(day);key=day.replace('-','')
    if meta.get('date')!=day:raise ValueError('metadata date mismatch')
    if not rows:raise ValueError('empty historical stock set')
    fields={name:f'{label}[{key}]' for name,label in [('amount','成交额'),('outer','外盘成交量'),('inner','内盘成交量'),('volume','成交量')]}
    total=Decimal(0);amount=Decimal(0);missing={};future=[];seen=set();covered=0;exchange_counts={'SH':0,'SZ':0,'BJ':0}
    for row in rows:
        code=row.get('股票代码','')
        if not CODE.fullmatch(code) or code in seen:raise ValueError('duplicate/non-A security')
        seen.add(code)
        listed=str(row.get('新股上市日期',''))
        if not re.fullmatch(r'\d{8}',listed):missing[code]='unverified listing date';continue
        if listed>key:future.append(code);continue
        try:
            values={name:unsigned(row.get(field)) for name,field in fields.items()}
            a,o,i,v=(values[name] for name in ('amount','outer','inner','volume'))
            if o+i>v*Decimal('1.001')+1:raise ValueError('direction volume exceeds total')
            if o+i==0:
                if a!=0 or v!=0:raise ValueError('direction absent for traded stock')
                net=Decimal(0)
            else:net=a*(o-i)/(o+i)
            total+=net;amount+=a;covered+=1;exchange_counts[code[-2:]]+=1
        except Exception as exc:missing[code]=str(exc)
    if not covered or not all(exchange_counts.values()):raise ValueError('missing exchange or all direction inputs')
    ref=unsigned(reference.get('amount_yi'))
    if not ref:raise ValueError('zero/unverified all-A reference')
    amount_yi=amount/YI;difference=(amount_yi/ref-1)*100
    if abs(difference)>1:raise ValueError('historical amount scope differs by over 1%; do not scale')
    expected=len(rows)-len(future)
    return {'date':day,'reference_time':None,'reference_period':'provider_daily_total','collected_at':meta['collected_at'],
            'phase':'historical_close','estimated_net_yi':float(total/YI),
            'covered':covered,'expected':expected,'missing':missing,'excluded_not_listed':future,
            'exchange_counts':exchange_counts,'complete':False,'input_coverage_complete':not missing,
            'historical_universe_verified':False,'estimate_kind':'historical_sample_estimate',
            'covered_amount_yi':float(amount_yi),'ths_reference_amount_yi':float(ref),'amount_difference_pct':float(difference),
            'source':'THSDK public readonly wencai dated daily buying/selling/turnover fields',
            'source_doc':'https://pypi.org/project/thsdk/','source_query':meta['query'],
            'raw_sha256':meta['sha256'],'raw_file':'raw-days/'+day+'.json',
            'reference_source':reference.get('source_url'),'formula':FORMULA,
            'scope_note':'Historical retrievable Shanghai/Shenzhen/Beijing A shares; future listings excluded. Historical delisted universe not fully verified; missing stocks not zeroed; sample is not scaled to all-A.',
            'is_actual_trade_direction_amount':False}


def build(source_dir,dates):
    root=Path(source_dir);reference=json.loads((root/'全A历史金额校验基准.json').read_text())
    days={};blocked={}
    for day in sorted(dates):
        try:
            raw=(root/'raw-days'/f'{day}.json').read_bytes()
            meta=json.loads((root/'metadata'/f'{day}.json').read_text())
            if hashlib.sha256(raw).hexdigest()!=meta['sha256']:raise ValueError('original data SHA mismatch')
            days[day]=summarize(day,json.loads(raw),meta,reference.get(day,{}))
        except Exception as exc:blocked[day]=type(exc).__name__+': '+str(exc)
    return {'schema':SCHEMA,'latest':max(days,default=None),'days':days,'blocked':blocked,
            'requested_dates':sorted(dates),'method':FORMULA,
            'publication_note':'Only historical sample estimates. Existing current quotes/production live direction remain unchanged.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir',type=Path,required=True)
    parser.add_argument('--dates-file',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();dates=json.loads(args.dates_file.read_text())
    if not isinstance(dates,dict):raise ValueError('date source must be saved history mapping')
    result=build(args.source_dir,dates)
    args.output.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n')
    print(json.dumps({'schema':SCHEMA,'requested':len(dates),'valid':len(result['days']),'blocked':result['blocked'],'first':min(result['days'],default=None),'last':result['latest']},ensure_ascii=False))

if __name__=='__main__':main()
