"""Exact-state, per-index historical replay. No fitting or trading actions."""
from math import isfinite
from statistics import fmean
from market_cycle_observation import INDEX, etf_flow, read_json

VERSION='phase-match-v1'
START='2016-01-01'
SPLIT='2024-01-01'


def sign(v): return (v>0)-(v<0)

def state(x,threshold=5):
    if any(v is None for v in x):return None
    bias,ret,flow=x
    return (-1 if bias<=-threshold else 1 if bias>=threshold else 0,sign(ret),sign(flow))

def verdict(x):
    b,r,f=x
    if b is None or r is None:return '行情不足'
    if b<=-5:return '偏底' if r>0 else '低位未转强'
    if b>=5:return '偏顶' if r<0 else '高位未转弱'
    return '无明确顶底倾向'

def observations(days,prices,etf,funds):
    out=[]
    for i,_ in enumerate(days):
        p=prices[i]; w=prices[i-59:i+1] if i>=59 else []
        bias=100*(p/fmean(w)-1) if w and None not in w else None
        ret=100*(p/prices[i-5]-1) if i>=5 and p and prices[i-5] else None
        flow=etf_flow(etf,days,funds,i-2,5) if i>=7 and days[i]>=START else None
        out.append((bias,ret,flow))
    return out

def path_event(ds,px,i,h):
    p=px[i]; near=px[i-10:i+11]; future=px[i+1:i+h+1]
    if len(near)!=21 or len(future)!=h or None in near or None in future:return None
    change=lambda q: 100*(q/p-1)
    return {'day':ds[i],'end':ds[i+h], 'bottom':p<=min(near)*1.03 and px[i+21]>=p*1.05,
            'top':p>=max(near)*.97 and px[i+21]<=p*.95,'ret':round(change(px[i+h]),5),
            'low':round(change(min(future)),5),'high':round(change(max(future)),5)}

def replay(ds,px,xs,h,threshold=5,baseline=False):
    target=state(xs[-1],threshold); events=[]; last=-1000
    if target is None and not baseline:return events
    for i in range(10,len(ds)-h):
        if ds[i]<START or (ds[i-10]<SPLIT<=ds[i+h]) or i-10<=last:continue
        key=state(xs[i],threshold)
        if key is None or (not baseline and key!=target):continue
        e=path_event(ds,px,i,h)
        if e is not None:events.append(e);last=i+h
    return events

def stats(events):
    return {'n':len(events),'top':sum(e['top'] for e in events),'bottom':sum(e['bottom'] for e in events),
            'avg':round(fmean(e['ret'] for e in events),4) if events else None,
            'worst':min((e['low'] for e in events),default=None),'best':max((e['high'] for e in events),default=None)}

def valid(x):return isinstance(x,(int,float)) and isfinite(x) and x>0

def build_phase(cn,raw,etf):
    end=cn['as_of']; series={}
    for c,(name,_,_) in INDEX.items():
        if raw['codes'].get(name)!=c:raise ValueError('指数映射错误：'+name)
        src={d:v for d,v in raw['index'][name].items() if d<=end and valid(v)}
        recent={r['date']:r['close'] for r in cn['prices'][c] if r['date']<=end and valid(r['close'])}
        overlaps=src.keys() & recent.keys()
        if len(overlaps)<20 or any(abs(src[d]-recent[d])>.05 for d in overlaps):raise ValueError('日线重叠段不一致：'+name)
        src.update(recent);series[c]=src
    days=sorted(series['sh000300'])
    if not days or days[-1]!=end:raise ValueError('缺少共同参考日')
    # Include missing dates as explicit holes using the common trading calendar.
    out={}
    for code,(name,_,funds) in INDEX.items():
        ds=[d for d in days if d>=min(series[code])];px=[series[code].get(d) for d in ds]; xs=observations(ds,px,etf,funds); x=xs[-1]; key=state(x)
        row={'name':name,'day':end,'flow_day':ds[-3],'values':x,'state':key,'view':verdict(x),'history':{},'sensitivity':{}}
        for h in (21,63):
            events=replay(ds,px,xs,h); baseline=replay(ds,px,xs,h,baseline=True)
            row['history'][str(h)]={'all':stats(events),'before':stats([e for e in events if e['day']<SPLIT]),
                 'after':stats([e for e in events if e['day']>=SPLIT]),'base':stats(baseline),'events':events}
        for threshold in (4,6):row['sensitivity'][str(threshold)]=stats(replay(ds,px,xs,21,threshold))
        row['start']=next((d for d,x in zip(ds,xs) if d>=START and state(x) is not None),None)
        out[code]=row
    return {'version':VERSION,'as_of':end,'indices':out}

def from_packet(cn,root):
    return build_phase(cn,read_json(root/'data/margin_balance.json'),read_json(root/'data/etf_share_history.json'))
