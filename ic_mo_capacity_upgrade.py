#!/usr/bin/env python3
"""Explicit authorized B30/S60+rolling-no-rebuy history/account migration.
Uses saved snapshots only; no market collection, no fabricated historical tail fills.
"""
import argparse,copy,datetime as dt,hashlib,json,os,shutil,sqlite3,tempfile
from pathlib import Path
import ic_mo_engine as engine
import ic_mo_iv as iv
import ic_mo_history as store
import ic_mo_history_refresh as hist
import ic_mo_simulation as sim
import ic_mo_update as update
from market_calendar import TZ
ROOT=Path(__file__).resolve().parent
VERSION='45d-otm5-delta75-Atail2-IV30-B30S60-RX'
ARCHIVE='data/ic_mo_archive/b30s60-rx-close-history.json'
BEFORE='data/ic_mo_archive/before-b30s60-rx-upgrade.json'
DATABASE='data/ic_mo_archive/b30s60-rx-versions.sqlite3'

def replay(snaps,initial,*,version=VERSION,day_caps=(30,60),put_cover=.75):
 state=copy.deepcopy(initial);rows=[]
 for raw in snaps:
  q=copy.deepcopy(raw);q['mo_iv_gate_enabled']=True;before=copy.deepcopy(state)
  state,tr=engine.step(state,q,q,q['date'],iv_gate=True,day_caps=day_caps,put_cover=put_cover)
  state['batches']=sim.fifo(before.get('batches',{}),[t|{'phase':'backtest_close','asof':q['asof']} for t in tr['trades']])
  fn=sum(n*q['futures'][k]['close']*200 for k,n in state['futures'].items())
  ov=sum(n*(q['options'][k]['close'] if q['options'][k]['close'] and q['options'][k]['volume'] else q['options'][k]['settle'])*100 for k,n in state['options'].items())
  dn=sum(n*abs(q['options'][k]['delta'])*q['index1000']*100 for k,n in state['options'].items())
  rows.append({'date':q['date'],'phase':'backtest_close','basis':'official_same_close_proxy','rule_version':version,'equity':state['equity'],'cash':state['cash'],'futures':copy.deepcopy(state['futures']),'options':copy.deepcopy(state['options']),'batches':copy.deepcopy(state['batches']),'a':tr['a'],'b':tr['b'],'c':tr['c'],'d':tr['d'],'atm_iv':q['atm_iv'],'margin':tr['margin'],'free':tr['free'],'option_value':ov,'coverage':dn/fn if fn else None,'protection_gap':max(0,fn*put_cover-dn),'trades':tr['trades'],'risk_reason':tr['risk_reason'],'put':tr['put'],'rolling_exits':copy.deepcopy(state['rolling_exits'])})
 return state,rows

def audit(rows,snaps,*,day_caps=(30,60)):
 assert len(rows)==len(snaps)
 cash=4e6;fut={};opts={};prev={};exits=set();batches={};count=0
 for r,q in zip(rows,snaps):
  assert r['date']==q['date'];exits.update(k for k in opts if q['options'][k]['days']<=10)
  cash+=sum(n*(q['futures'][k]['close']-prev[k])*200 for k,n in fut.items());used={};buys=sells=0
  for t in r['trades']:
   k=t['code'];n=t['quantity'];option=t['asset']=='option';expiry=t['tag']=='expiry_cash';quote=q['options' if option else 'futures'][k];px=quote['settle'] if expiry else quote['close'];assert px==t['price']
   fee=abs(n)*(2 if expiry else 120 if option else 20 if n>0 else 50);assert fee==t['fee'];cash-=fee
   if option:
    cash-=n*px*100
    if not expiry:used[k]=used.get(k,0)+abs(n);buys+=max(n,0);sells+=max(-n,0)
    if n>0:assert k not in exits and 0<q['atm_iv']['value']<.30
   target=opts if option else fut;target[k]=target.get(k,0)+n;assert target[k]>=0
   if not target[k]:del target[k]
   bs=batches.setdefault(k,[])
   if n>0:bs.append([r['date'],n,px])
   else:
    left=-n
    while left:
     assert bs;z=min(left,bs[0][1]);bs[0][1]-=z;left-=z
     if not bs[0][1]:bs.pop(0)
   if not bs:batches.pop(k,None)
   count+=1
  assert buys<=day_caps[0] and sells<=day_caps[1]
  for k,n in used.items():assert n<=int(min(q['options'][k]['volume'],q['options'][k]['prior_volume'])*.01)
  assert fut==r['futures'] and opts==r['options'];assert abs(cash-r['cash'])<1e-5
  value=sum(n*(q['options'][k]['close'] if q['options'][k]['close'] and q['options'][k]['volume'] else q['options'][k]['settle'])*100 for k,n in opts.items());assert abs(cash+value-r['equity'])<1e-5
  assert batches=={k:[[b['date'],b['qty'],b['price']] for b in bs] for k,bs in r['batches'].items()};prev={k:q['futures'][k]['close'] for k in fut}
 return {'days':len(rows),'trades':count,'prices_cash_fees_fifo_iv_capacity_no_rebuy':'passed'}

def migrate(packet,state,rows,at):
 if packet.get('rule_version')==VERSION and packet['history_refresh'].get('rule_version')==VERSION:return False
 snap=copy.deepcopy(packet['previous_signal']);snap['mo_iv_gate_enabled']=True
 if state['date']!=snap['date']:raise ValueError('terminal/latest official snapshot mismatch')
 marked,_=sim.mark(state,snap);assert abs(marked['equity']-state['equity'])<1e-5
 packet['rule_version']=VERSION;packet['config']=copy.deepcopy(engine.CFG)
 packet['basis']='2022-07-22起400万元；B30/S60＋滚动禁补买官方同日收盘历史与后续尾盘执行账本'
 packet.pop('legacy_close_before_migration',None);packet.pop('simulation_legacy_history',None)
 packet['policy']={**packet.get('policy',{}),'version':VERSION,'execution_effective_date':'2026-12-03','authorized_at':at,'day_buy_lots':30,'day_sell_lots':60,'rolling_no_rebuy':True,'reference':snap.get('atm_iv'),'note':'买入30张/日、卖出60张/日分别累计；滚动退出旧约不得补买；旧版本完整留档'}
 new={'version':sim.VERSION,'origin':'b30s60_rx_history_terminal','origin_asof':snap['asof'],'rebased_at':at,'rule_version':VERSION,'state':copy.deepcopy(state),'events':[{'date':snap['date'],'asof':snap['asof'],'phase':'history_rebase','trades':[],'equity':state['equity'],'note':'新版历史末态衔接，非当天交易'}],'before_day':{'date':snap['date'],'state':copy.deepcopy(state)},'preview_executed':None,'reviewed_date':snap['date'],'pending':None,'asof':snap['asof'],'snapshot':snap,'holdings':update.holdings(state,snap)}
 after,rec=sim.record(state,snap,'close');rec['expected']=update.holdings(state,snap);rec['published_at']=at;rec['review']={'execution':'rebase_close_reference_only','correction_next_open':after['futures']!=state['futures'] or after['options']!=state['options'],'preview_available':False};rec['order_note']='继承新版历史末态不是本次交易；下一有效尾盘执行、收盘复核'
 sim.preserve_signal_time(rec,packet.get('close'),at)
 if rec['review']['correction_next_open']:new['pending']={'signal_date':snap['date'],'ic_target':copy.deepcopy(rec['ic_target']),'mo_target':copy.deepcopy(rec['mo_target']),'record':{k:rec[k] for k in ('a','b','c','d','cinfo','cool','d_pnl')}}
 oldmeta=copy.deepcopy(packet['history_refresh'])
 packet.update(simulation=new,close=rec,preview=None,signal_history=[],history_live=[],state=copy.deepcopy(state),previous_signal=snap,latest=snap['date'])
 packet['history']=[{'date':r['date'],'trades':copy.deepcopy(r['trades']),'rule_version':VERSION} for r in rows[-90:]]
 sim.archive(packet,rec,'close')
 packet['history_refresh']={'schema':store.SCHEMA,'rule_version':VERSION,'start':rows[0]['date'],'end':rows[-1]['date'],'days':len(rows),'path':ARCHIVE,'old_path':oldmeta['path'],'database':DATABASE,'before_packet':BEFORE,'before_sha256':None,'basis':'official_same_close_proxy','generated_at':at,'metrics':hist.metrics(rows),'old_metrics':oldmeta['metrics'],'terminal_state':copy.deepcopy(state),'note':'B30/S60与滚动禁补买完整历史；历史末态衔接当前执行仓，后续真实时间快照另记'}
 packet['forward_rebase']={'date':snap['date'],'at':at,'rule_version':VERSION,'basis':'historical_close_proxy_to_forward','old_packet':BEFORE,'note':'旧版本全包留存；历史末态衔接不计为买卖，预判从下一有效快照开始'}
 packet['capacity_upgrade']={'rule_version':VERSION,'at':at,'old_packet':BEFORE,'old_rule_version':oldmeta['rule_version'],'old_history_path':oldmeta['path'],'old_database':oldmeta['database'],'effective_date':'2026-12-03'}
 packet['updated']=at;packet['generation']+=1
 return True

def main():
 a=argparse.ArgumentParser();a.add_argument('--snapshots',required=True,type=Path);a.add_argument('--initial',required=True,type=Path);a.add_argument('--research-reference',required=True,type=Path);a.add_argument('--apply',action='store_true');args=a.parse_args()
 target=ROOT/'data/ic_mo_strategy.json';raw=target.read_bytes();packet=json.loads(raw)
 if packet.get('rule_version')==VERSION:print('{"state":"already_upgraded"}');return
 assert iv.RULE_VERSION==VERSION and engine.CFG['day_buy_lots']==30 and engine.CFG['day_sell_lots']==60
 snaps=json.loads(args.snapshots.read_bytes());initial=json.loads(args.initial.read_bytes());reference=json.loads(args.research_reference.read_bytes())
 # Extend the frozen research period only with already published official snapshots.
 if packet['previous_signal']['date']>snaps[-1]['date']:
  q=copy.deepcopy(packet['previous_signal']);assert q['delta_kind']=='official' and q['date']==packet['latest']
  if update.next_session(dt.date.fromisoformat(snaps[-1]['date'])).isoformat()!=q['date']:raise ValueError('saved official snapshots leave a date gap')
  for k,v in q['options'].items():v['prior_volume']=snaps[-1]['options'].get(k,{}).get('volume',0)
  snaps.append(q)
 state,rows=replay(snaps,initial)
 fields=('date','equity','cash','futures','options','a','b','c','d','trades')
 assert len(reference['rows'])<=len(rows)
 for r,ref in zip(rows,reference['rows']):
  for k in fields:assert r[k]==ref[k],('research mismatch',r['date'],k)
 checked=audit(rows,snaps);at=dt.datetime.now(TZ).isoformat(timespec='seconds');migrate(packet,state,rows,at);packet['history_refresh']['before_sha256']=hashlib.sha256(raw).hexdigest()
 result={'state':'validated','rule_version':VERSION,'research_period_parity_days':len(reference['rows']),'verification':checked,'inputs':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (args.snapshots,args.initial,args.research_reference)},'metrics':hist.metrics(rows),'terminal':{'date':state['date'],'futures':state['futures'],'options':state['options'],'equity':state['equity']},'pending':packet['simulation']['pending']}
 if args.apply:
  arc=ROOT/'data/ic_mo_archive';old_db=ROOT/json.loads(raw)['history_refresh']['database'];temp=arc/'b30s60-rx-versions.staging.sqlite3'
  if temp.exists():raise ValueError('staging archive exists; inspect before retry')
  shutil.copyfile(old_db,temp);db=store.open_db(temp);store.register(db,VERSION,at,{'cfg':engine.CFG,'grid':engine.GRID,'iv_gate':True,'rolling_no_rebuy':True,'execution':'same_close_proxy'},b'\n'.join((ROOT/f).read_bytes() for f in ('ic_mo_engine.py','ic_mo_iv.py','ic_mo_simulation.py')))
  store.snapshot(db,'published_packet','before-b30s60-rx-upgrade',raw)
  for r in rows:store.put_row(db,VERSION,r)
  db.commit();assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok';db.close()
  if target.read_bytes()!=raw:raise ValueError('concurrent strategy write; do not apply')
  store.save_immutable(ROOT/BEFORE,raw);store.save_immutable(ROOT/ARCHIVE,store.canonical({'schema':store.SCHEMA,'rule_version':VERSION,'metrics':hist.metrics(rows),'basis':'官方同日收盘代理','generated_at':at,'rows':rows}))
  os.replace(temp,ROOT/DATABASE);update.write_json_atomic(target,packet,ensure_ascii=False,separators=(',',':'),allow_nan=False)
  store.save_immutable(arc/'b30s60-rx-verification.json',store.canonical(result));result['state']='upgraded'
 print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
