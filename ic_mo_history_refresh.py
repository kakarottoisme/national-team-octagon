#!/usr/bin/env python3
"""Explicit one-time history refresh; official close proxy, never fake 14:45 fills."""
import argparse,copy,datetime as dt,hashlib,json,math,subprocess,zlib,zipfile,re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import ic_mo_engine as e
import ic_mo_update as u
import ic_mo_iv as iv
import ic_mo_simulation as sim
import ic_mo_history as store
ROOT=Path(__file__).resolve().parent
OLD='45d-otm5-delta75-Atail2'
NEW='45d-otm5-delta75-Atail2-IV30' # Frozen first IV migration; later upgrades have their own versions.

def initial(data,start):
 b=0
 for d in sorted(x for x in data['features']['IC'] if x<start)[-500:]:
  f=data['features']['IC'][d];b=2 if f['close']>f['ma250']*1.01 else 0 if f['close']<f['ma250']*.99 else b
 return {'date':(dt.date.fromisoformat(start)-dt.timedelta(days=1)).isoformat(),'cash':4e6,'equity':4e6,'cumf':0.,'danchor':0.,'b':b,'c':0,'d':0,'peak':4e6,'cool':0,'fprev':{},'futures':{},'options':{},'cinfo':{},'batches':{}}

def original_ivs(D,cache):
 out={};manifest=[]
 for file in sorted(Path(cache).glob('*.zip')):
  raw=file.read_bytes();manifest.append({'file':file.name,'sha256':hashlib.sha256(raw).hexdigest()})
  with zipfile.ZipFile(file) as z:
   for name in z.namelist():
    m=re.search(r'(\d{8})_1\.csv$',name)
    if not m:continue
    v=m[1];date=f'{v[:4]}-{v[4:6]}-{v[6:]}'
    if date in D['options']['MO']:out[date]=u.official_iv(z.read(name),date,D['index']['IM'][date])
 for file in sorted(Path(cache).glob('*.csv')):
  v=file.stem
  if not re.fullmatch(r'\d{8}',v):continue
  date=f'{v[:4]}-{v[4:6]}-{v[6:]}'
  if date in D['options']['MO']:out[date]=u.official_iv(file.read_bytes(),date,D['index']['IM'][date])
 expected=set(D['options']['MO']);assert expected<=set(out),'original IV dates missing';assert all(out[d]['value'] is not None for d in expected),'invalid historical paired IV'
 return out,manifest


def make_snapshot(D,date,prior,ivs):
 fq={k:dict(q,expiry=D['expiry'][k],days=(dt.date.fromisoformat(D['expiry'][k])-dt.date.fromisoformat(date)).days) for k,q in D['futures']['IC'][date].items()}
 full={k:dict(q,strike=D['option_details']['MO'][date][k]['strike'],days=D['option_details']['MO'][date][k]['dte'],expiry=D['expiry'][k]) for k,q in D['options']['MO'][date].items()}
 proxy=copy.deepcopy(ivs[date])
 opts={k:q for k,q in full.items() if '-P-' in k and (q.get('delta') is not None or q['days']==0)}
 for k,q in opts.items():q['prior_volume']=D['options']['MO'].get(prior,{}).get(k,{}).get('volume',0)
 return {'date':date,'asof':date+'T15:00:00+08:00','index500':D['index']['IC'][date],'index1000':D['index']['IM'][date],'ma250':D['features']['IC'][date]['ma250'],'futures':fq,'options':opts,'delta_kind':'official','atm_iv':proxy,'sources':[{'url':q['source']} for q in fq.values() if q.get('source')][:1]}

def metrics(rows):
 eq=[4e6]+[r['equity'] for r in rows];ret=[b/a-1 for a,b in zip(eq,eq[1:])];peak=4e6;mdd=0
 for value in eq:peak=max(peak,value);mdd=max(mdd,1-value/peak)
 mean=math.fsum(ret)/len(ret);sd=math.sqrt(math.fsum((r-mean)**2 for r in ret)/(len(ret)-1));years=(dt.date.fromisoformat(rows[-1]['date'])-dt.date.fromisoformat(rows[0]['date'])).days/365.25;cagr=(eq[-1]/4e6)**(1/years)-1
 return {'start':rows[0]['date'],'end':rows[-1]['date'],'days':len(rows),'initial':4e6,'terminal_equity':eq[-1],'cagr':cagr,'mdd':mdd,'sharpe':mean/sd*math.sqrt(252),'calmar':cagr/mdd,'fees':sum(t['fee'] for row in rows for t in row['trades'])}

def replay(snaps,D,enabled):
 if iv.RULE_VERSION!=NEW:raise ValueError('旧规则重放入口已冻结，不能用新引擎生成旧版本')
 state=initial(D,snaps[0]['date']);rows=[];before_last=None;trace=None
 for snap in snaps:
  before=copy.deepcopy(state);q=copy.deepcopy(snap);q['mo_iv_gate_enabled']=enabled
  state,trace=e.step(state,q,q,q['date'],iv_gate=enabled);state['batches']=sim.fifo(before['batches'],[t|{'phase':'backtest_close','asof':q['asof']} for t in trace['trades']]);fn=sum(n*q['futures'][k]['close']*200 for k,n in state['futures'].items());ov=sum(n*(q['options'][k]['close'] if q['options'][k]['close'] and q['options'][k]['volume'] else q['options'][k]['settle'])*100 for k,n in state['options'].items());de=sum(n*abs(q['options'][k]['delta'])*q['index1000']*100 for k,n in state['options'].items())
  assert abs(state['equity']-state['cash']-ov)<1e-5
  for pack in [state['futures'],state['options']]:
   for k,n in pack.items():assert n==sum(x['qty'] for x in state['batches'][k])
  used={}
  for t in trace['trades']:
   if t['asset']=='option' and t['tag']!='expiry_cash':used[t['code']]=used.get(t['code'],0)+abs(t['quantity'])
   if enabled and t['asset']=='option' and t['quantity']>0:assert q['atm_iv']['value'] is not None and q['atm_iv']['value']<.30
  option_trades=[t for t in trace['trades'] if t['asset']=='option' and t['tag']!='expiry_cash']
  assert sum(max(t['quantity'],0) for t in option_trades)<=e.CFG['day_buy_lots']
  assert sum(max(-t['quantity'],0) for t in option_trades)<=e.CFG['day_sell_lots']
  for k,n in used.items():assert n<=int(min(q['options'][k]['volume'],q['options'][k]['prior_volume'])*.01)
  rows.append({'date':q['date'],'phase':'backtest_close','basis':'official_same_close_proxy','rule_version':NEW if enabled else OLD,'equity':state['equity'],'cash':state['cash'],'futures':copy.deepcopy(state['futures']),'options':copy.deepcopy(state['options']),'batches':copy.deepcopy(state['batches']),'a':trace['a'],'b':trace['b'],'c':trace['c'],'d':trace['d'],'atm_iv':q['atm_iv'],'margin':trace['margin'],'free':trace['free'],'option_value':ov,'coverage':de/fn if fn else None,'protection_gap':max(0,fn*.75-de),'trades':trace['trades'],'risk_reason':trace['risk_reason'],'put':trace['put']});before_last=before
 return state,rows,before_last,trace

def main():
 a=argparse.ArgumentParser();a.add_argument('--data',required=True);a.add_argument('--cache',required=True);args=a.parse_args();path=ROOT/'data/ic_mo_strategy.json'
 if iv.RULE_VERSION!=NEW:raise ValueError('旧IV30回刷入口已冻结；使用ic_mo_capacity_upgrade.py，不得覆盖旧规则档案')
 existing=json.loads(path.read_bytes())
 if existing.get('history_refresh',{}).get('rule_version')==NEW:
  db=__import__('sqlite3').connect(ROOT/existing['history_refresh']['database']);assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok';db.close();print('{"state":"already_refreshed_no_replay"}');return
 D=json.loads(Path(args.data).read_bytes());ivs,source_manifest=original_ivs(D,args.cache);rawold=(ROOT/'data/ic_mo_archive/before-iv30-history-refresh-20261201.json').read_bytes() if (ROOT/'data/ic_mo_archive/before-iv30-history-refresh-20261201.json').exists() else path.read_bytes();rawstart=path.read_bytes();packet=json.loads(rawold);end=packet['latest'];now=dt.datetime.now(u.TZ).isoformat(timespec='seconds');archive=ROOT/'data/ic_mo_archive';archive.mkdir(exist_ok=True)
 sha=store.save_immutable(archive/'before-iv30-history-refresh-20261201.json',rawold)
 code=b'\n'.join((ROOT/f).read_bytes() for f in ['ic_mo_engine.py','ic_mo_iv.py','ic_mo_simulation.py'])
 db=store.open_db(archive/'history-verified.sqlite3');store.snapshot(db,'published_packet','before-iv30-refresh-20261201',rawold);store.register(db,OLD,now,{'cfg':e.CFG,'grid':e.GRID,'iv_gate':False,'execution':'same_close_proxy'},code);store.register(db,NEW,now,{'cfg':e.CFG,'grid':e.GRID,'iv_gate':True,'threshold':.30,'exemptions':'none','execution':'same_close_proxy'},code)
 index=dict(D['index']['IC']);im=dict(D['index']['IM']);latest_hist={x['date']:x['close'] for x in packet['index_history']};index.update(latest_hist)
 with ThreadPoolExecutor(max_workers=2) as pool:r0,r1=list(pool.map(u.fetch,[u.legacy.INDEX_URL,u.INDEX1000]))
 ix=u.index_series(r0);ixm=u.index_series(r1);index.update({d:v for d,v in ix.items() if d<=end});im.update({d:v for d,v in ixm.items() if d<=end})
 start='2022-07-22';days=sorted(d for d in D['futures']['IC'] if start<=d<=end);snaps=[];prior=sorted(x for x in D['futures']['IC'] if x<start)[-1]
 for date in days:snaps.append(make_snapshot(D,date,prior,ivs));prior=date
 day=dt.date.fromisoformat(days[-1])+dt.timedelta(days=1)
 while day.isoformat()<=end:
  date=day.isoformat()
  if u.is_trading_day(day):
   if date not in index or date not in im:raise ValueError('same-day index missing '+date)
   hist=[index[d] for d in sorted(index) if d<=date][-250:];ymd=date.replace('-','');url=u.CSV_URL.format(ym=ymd[:6],dd=ymd[6:],ymd=ymd);raw,snap,meta=u.fetch_official_snapshot(url,date,index[date],im[date],math.fsum(hist)/250);snap['sources']=[{'url':url,'sha256':meta['sha256']}]
   store.snapshot(db,'official_csv',date,raw)
   for k,q in snap['options'].items():q['prior_volume']=snaps[-1]['options'].get(k,{}).get('volume',0)
   snaps.append(snap)
  day+=dt.timedelta(days=1)
 assert snaps[-1]['date']==end
 states={};rowsby={}
 for enabled,version in [(False,OLD),(True,NEW)]:
  state,rows,before,trace=replay(snaps,D,enabled);states[version]=state;rowsby[version]=rows
  for row in rows:store.put_row(db,version,row)
  store.export(db,version,archive/('iv30-close-history-verified.json' if enabled else 'ungated-close-history-verified.json'),{'metrics':metrics(rows),'basis':'官方同日收盘代理；非历史14:45实盘','generated_at':now})
 db.commit();assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok';db.close()
 # Refresh historical view only: forward saved-tail account is not reseeded by a hindsight curve.
 packet['history_refresh']={'schema':store.SCHEMA,'rule_version':NEW,'start':start,'end':end,'days':len(snaps),'path':'data/ic_mo_archive/iv30-close-history-verified.json','old_path':'data/ic_mo_archive/ungated-close-history-verified.json','database':'data/ic_mo_archive/history-verified.sqlite3','before_packet':'data/ic_mo_archive/before-iv30-history-refresh-20261201.json','before_sha256':sha,'basis':'official_same_close_proxy','generated_at':now,'metrics':metrics(rowsby[NEW]),'old_metrics':metrics(rowsby[OLD]),'note':'历史回刷为独立反事实回测；真实保存的尾盘主执行仓位不重置，不据此下单','terminal_state':states[NEW]}
 packet.setdefault('history_live',[]);packet['updated']=now;packet['generation']+=1
 assert path.read_bytes()==rawstart;path.write_bytes(store.canonical(packet));print(json.dumps(packet['history_refresh'],ensure_ascii=False))
if __name__=='__main__':main()
