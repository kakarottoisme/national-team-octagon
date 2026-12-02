"""Rebuild ETF grouped daily/5-minute history; original archives retained verbatim.
Historical 5-minute bars NEVER produce a one-minute >1bn statistic.
"""
import argparse, concurrent.futures, copy, datetime as dt, hashlib, json, math, urllib.request
from pathlib import Path
from backend_common import ETF_GROUPS, estimated_large_minutes
from backend_io import write_json_atomic
from etf_groups import VERSION
ROOT=Path(__file__).resolve().parent
TIMES=[f'{m//60:02d}{m%60:02d}' for a,b in ((575,690),(785,900)) for m in range(a,b+1,5)]


def download(cache, code, scale):
    path=cache/f'{code}-{scale}.json'
    url=f'https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData?symbol={code}&scale={scale}&ma=no&datalen=1023'
    if not path.exists():
        request=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Referer':'https://finance.sina.com.cn/'})
        with urllib.request.urlopen(request,timeout=20) as r:raw=r.read()
        rows=json.loads(raw)
        if not isinstance(rows,list) or not rows:raise ValueError(code+': empty history')
        path.write_bytes(raw)
    raw=path.read_bytes();rows=json.loads(raw)
    return rows, {'url':url,'sha256':hashlib.sha256(raw).hexdigest(),'rows':len(rows),'first':rows[0]['day'],'last':rows[-1]['day']}


def days(rows, interval):
    tables={}
    for r in rows:
        day=r['day'][:10];t=r['day'][11:16].replace(':','')
        if t>'1500':continue
        if day not in tables:tables[day]={}
        if t in tables[day]:raise ValueError('duplicate bar')
        amount=float(r['amount'])
        if not math.isfinite(amount) or amount<0:raise ValueError('invalid amount')
        tables[day][t]={'p':float(r['close']),'a':amount/1e8}
    return {d:t for d,t in tables.items() if (set(t)=={'1030','1130','1400','1500'} if interval==60 else set(t)==set(TIMES))}


def generate(cache):
    codes=[c for _,cs in ETF_GROUPS for c in cs]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        results=dict(zip([(c,s) for c in codes for s in (5,60)],pool.map(lambda x:download(cache,*x),[(c,s) for c in codes for s in (5,60)])))
    tables={key:days(rows,key[1]) for key,(rows,_) in results.items()}
    verified_zero_bars=[]
    for code in codes:
        raw_days={}
        for r in results[code,5][0]:raw_days.setdefault(r['day'][:10],{})[r['day'][11:16].replace(':','')]={'p':float(r['close']),'a':float(r['amount'])/1e8}
        for day,rows in raw_days.items():
            if day in tables[code,5] or day not in tables[code,60]:continue
            if not set(rows).issubset(TIMES) or not 44<=len(rows)<48:continue
            # A missing bar is accepted as zero ONLY when independently dated 60m totals
            # account for every yuan (<=1 yuan rounding). No price interpolation.
            gap=abs(math.fsum(x['a'] for x in rows.values())-math.fsum(x['a'] for x in tables[code,60][day].values()))
            if gap>1e-8:continue
            missing=sorted(set(TIMES)-set(rows))
            tables[code,5][day]={t:rows.get(t,{'p':None,'a':0.0}) for t in TIMES}
            verified_zero_bars.append({'code':code,'date':day,'times':missing,'amount_gap_yuan':gap*1e8})
    latest=max(max(tables[(c,60)],default='') for c in codes)
    now=dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    if now.hour<15 or (now.hour==15 and now.minute<5):latest=min(latest,(now.date()-dt.timedelta(days=1)).isoformat())
    common=set.intersection(*(set(tables[c,60]) for c in codes));common=sorted(d for d in common if d<=latest)
    if not common:raise ValueError('no complete common history')
    daily={c:{d:round(math.fsum(v['a'] for v in table.values()),4) for d,table in tables[c,60].items()} for c in codes}
    group_daily={}
    for name,cs in ETF_GROUPS:
        ds=sorted(d for d in set.intersection(*(set(daily[c]) for c in cs)) if d<=latest)
        group_daily[cs[0]]={'name':name,'members':list(cs),'days':[[d,round(math.fsum(daily[c][d] for c in cs),4)] for d in ds]}
    totals=[[d,round(math.fsum(daily[c][d] for c in codes),4)] for d in common]
    turnover={'v':'2','group_version':VERSION,'source':'Sina 60-minute amount; complete common dates only','codes':group_daily,'total_days':totals,'window':[common[0],common[-1]],'n_days':len(common),'avg20':round(math.fsum(x[1] for x in totals[-20:])/min(20,len(totals)),2),'avg60':round(math.fsum(x[1] for x in totals[-60:])/min(60,len(totals)),2),'generated_at':now.isoformat()}
    original_path=ROOT/'archive/etf-single-v1/data/history.json'
    old=json.loads((original_path if original_path.exists() else ROOT/'data/history.json').read_text());history={};minutes={};report={'verified_zero_bars':verified_zero_bars,'daily_window':turnover['window'],'daily_days':len(common),'groups':{},'historical_minutes':{},'sources':{f'{c}-{s}':meta for (c,s),(_,meta) in results.items()}}
    baseline={};overview={};missing=[]
    for name,cs in ETF_GROUPS:
        good=set.intersection(*(set(tables[c,5]) for c in cs));good=sorted(d for d in good if d<=latest)
        valid=[]
        for d in good:
            if d not in common:continue
            # Cross-check complete 5-minute sums vs complete 60-minute amount.
            if any(abs(math.fsum(x['a'] for x in tables[c,5][d].values())-daily[c][d])/max(daily[c][d],.0001)>.01 for c in cs):continue
            valid.append(d)
        chosen=valid[-20:];report['groups'][name]={'members':list(cs),'baseline_days':len(chosen),'baseline_window':[chosen[0],chosen[-1]] if chosen else None}
        if len(chosen)<20:raise ValueError(name+': fewer than 20 verified complete 5m days')
        values=[];tails=[];curves=[]
        for d in chosen:
            a=[math.fsum(tables[c,5][d][t]['a'] for c in cs) for t in TIMES];total=math.fsum(a);running=0;curve=[]
            for v in a:running+=v;curve.append(running/total)
            values.append(total);curves.append(curve);tails.append(math.fsum(a[-6:])/total)
        avg=math.fsum(values)/len(values)
        # Mean cumulative amount denominator, not mean fractions times mean totals.
        cum=[math.fsum(sum([math.fsum(tables[c,5][d][t]['a'] for c in cs) for t in TIMES[:i+1]]) for d in chosen)/len(chosen) for i in range(48)]
        baseline[cs[0]]={'members':list(cs),'curve':[v/avg for v in cum],'avg_amt_yi':avg,'tail_share':math.fsum(tails)/len(tails),'sample_days':20,'first_day':chosen[0],'last_day':chosen[-1]}
        for d in old:
            history.setdefault(d,{k:v for k,v in old[d].items() if k.startswith('上证')})
            history[d][name]=None
            row=minutes.setdefault(d,{'date':d,'group_version':VERSION,'etfs':{}})
            if d in valid:
                a=[round(math.fsum(tables[c,5][d][t]['a'] for c in cs),4) for t in TIMES]
                primary=cs[0];mp=ROOT/f'data/minutes/{d}.json';orig=json.loads(mp.read_text()) if mp.exists() else {}
                pre=orig.get('etfs',{}).get(primary,{}).get('pre')
                row['etfs'][primary]={'t':TIMES,'p':[tables[primary,5][d][t]['p'] for t in TIMES],'a':a,'pre':pre,'amt':round(math.fsum(a),4),'interval_minutes':5,'interpolated':False,'members':list(cs),'group_version':VERSION,'price_kind':'primary_etf','net_buy':None}
    for d in common:
        history.setdefault(d,{'合计':None})
    total_by_date=dict(totals)
    grouped_by_date={x['name']:dict(x['days']) for x in group_daily.values()}
    for d,row in sorted(history.items()):
        row['合计']=None;row['总成交额']=total_by_date.get(d)
        row['各组成交额']={name:values.get(d) for name,values in grouped_by_date.items()}
        overview[d]={'time':'15:00','net_buy_yi':None,'net_covered':0,'total_amt_yi':row['总成交额'],'same_time_ratio':None,'same_time_den_yi':None,'same_time_covered':0,'group_version':VERSION}
        prior=[v for day,v in totals if day<d][-20:]
        if len(prior)==20 and row['总成交额'] is not None:
            denominator=math.fsum(prior)/20
            overview[d].update(same_time_ratio=row['总成交额']/denominator,same_time_den_yi=denominator,same_time_covered=7)
        if d not in minutes:continue
        packet=minutes[d];original=ROOT/f'data/minutes/{d}.json'
        if original.exists():packet['index_minutes']=json.loads(original.read_text()).get('index_minutes',{})
        report['historical_minutes'][d]={'interval':5,'groups':len(packet['etfs']),'one_minute_large_amount':None}
    return history,minutes,turnover,{'group_version':VERSION,'codes':baseline,'generated_at':now.isoformat(),'sample_days':20,'errors':{},'method':'mean cumulative group amount over 20 complete days; fixed constituents'}, {'schema':'historical-overview-1','days':overview,'method':'fixed groups; daily amounts from 60m; missing 1m statistics remain null'},report


def main():
    p=argparse.ArgumentParser();p.add_argument('--cache',type=Path,required=True);p.add_argument('--apply',action='store_true');args=p.parse_args()
    h,m,t,b,o,report=generate(args.cache)
    args.cache.parent.joinpath('回刷验收.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    if args.apply:
        originals=ROOT/'archive/etf-single-v1';originals.mkdir(parents=True,exist_ok=True)
        paths=['data/history.json','data/historical_overview.json','preview-data/turnover-history.json','preview-data/turnover-baseline.json']+[f'data/minutes/{d}.json' for d in m]
        for file in paths:
            src=ROOT/file;dst=originals/file
            if src.exists() and not dst.exists():dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(src.read_bytes())
        for d,doc in m.items():write_json_atomic(ROOT/f'data/minutes/{d}.json',doc,separators=(',',':'))
        write_json_atomic(ROOT/'data/history.json',h,ensure_ascii=False,indent=1)
        write_json_atomic(ROOT/'data/historical_overview.json',o,ensure_ascii=False,indent=1)
        write_json_atomic(ROOT/'preview-data/turnover-history.json',t,ensure_ascii=False,separators=(',',':'))
        write_json_atomic(ROOT/'preview-data/turnover-baseline.json',b,ensure_ascii=False,separators=(',',':'))
    print(json.dumps({k:v for k,v in report.items() if k!='sources'},ensure_ascii=False))
if __name__=='__main__':main()
