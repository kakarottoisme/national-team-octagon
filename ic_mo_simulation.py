"""Main same-close ledger and isolated legacy tail/open comparison routines."""
import copy, datetime as dt
from ic_mo_engine import step, replay_costs, CFG, contract_capacity, roll_bridge_size
from ic_mo_fees import trade_fee, book_ic_fill, ic_opened_today
from ic_mo_iv import policy,RULE_VERSION,D_PROTECTION_RULE_VERSION,EFFECTIVE_DATE,version_for_day

VERSION='preview-primary-1'
CLOSE_LEDGER='official-same-close-1'

def enable_close_ledger(packet):
 """Carry the last completed main book, never replace it with the research state."""
 sim=packet['simulation']
 if sim.get('accounting')==CLOSE_LEDGER:return False
 if sim.get('reviewed_date')!=sim['state']['date'] or sim.get('asof')!=(packet.get('close') or {}).get('snapshot',{}).get('asof'):
  raise ValueError('收盘记账须从最后已复核的主仓承接')
 if any(e['date']>sim['reviewed_date'] for e in sim['events']):
  raise ValueError('主仓有尚未收盘的执行，停止切换')
 sim.update(accounting=CLOSE_LEDGER, accounting_anchor=sim['state']['date'])
 packet['basis']='官方同日收盘代理历史；主模拟按收盘结账，既有前向记录保留'
 return True

def main_variant(packet,snap,variant):
 result=dict(variant or {})
 transition=packet.get('d_protection_transition') or {}
 effective=transition.get('effective_date')
 if effective and snap['date']>=effective:
  result['d_protection_prior']=packet['simulation'].get('snapshot') or {}
 return result


def save_preview(packet,snap,holdings,published_at,variant=None):
 sim=packet['simulation'];day=snap['date']
 if sim.get('preview_saved')==day or (packet.get('preview') or {}).get('snapshot',{}).get('date')==day:return False
 if sim['reviewed_date']>=day:raise ValueError('收盘后不倒填预判')
 before=sim['state'];_,rec=record(before,snap,'preview',main_variant(packet,snap,variant))
 rec.update(expected=holdings(before,snap),published_at=published_at,order_note='尾盘预判仅作参考，不写入收盘模拟仓')
 packet['preview']=rec;archive(packet,rec,'preview');sim['preview_saved']=day
 return True

def book_close(packet,snap,holdings,published_at,variant=None):
 sim=packet['simulation'];day=snap['date']
 if sim.get('reviewed_date')==day:return False
 if (snap.get('delta_kind')!='official' or not snap.get('sources') or
     snap.get('asof')!=day+'T15:00:00+08:00' or sim['state']['date']>=day):
  raise ValueError('收盘记账须使用有效同日官方收盘快照与前日主仓')
 before=sim['state'];after,rec=record(before,snap,'close',main_variant(packet,snap,variant))
 for trade in rec['trades']:
  trade['phase']='expiry' if trade['tag']=='expiry_cash' else 'close_execution'
 # Store the tagged FIFO batches as the sole source of the post-close projection.
 after['batches']=fifo(before.get('batches',{}),rec['trades'])
 post=holdings(after,snap)
 rec.update(expected=holdings(before,snap),post_close_holdings=post,published_at=published_at,
            order_note='按当日各合约官方收盘价更新模拟持仓；预判不入账',
            review={'execution':'same_close_model','preview_available':sim.get('preview_saved')==day,'correction_next_open':False})
 expire_open_residual(packet,day) # Preserve a legacy residual in audit; never fill it at the open.
 sim['before_day']={'date':day,'state':copy.deepcopy(before)}
 event(sim,after,rec['trades'],'close_execution',snap)
 sim.update(reviewed_date=day,pending=None,holdings=post)
 packet['close']=rec;archive(packet,rec,'close')
 return True

def mark(state,snap,settle_expiry=False):
 s=copy.deepcopy(state)
 for k,n in s['futures'].items():
  q=snap['futures'].get(k)
  if not q or not q.get('close') or q['close']<=0:raise ValueError('simulation held IC reference missing '+k)
  pnl=n*(q['close']-s['fprev'][k])*200;s['cash']+=pnl;s['cumf']+=pnl
 s['fprev']={k:snap['futures'][k]['close'] for k in s['futures']}
 expiry=[]
 for k,n in list(s['options'].items()):
  q=snap['options'].get(k)
  if not q:raise ValueError('simulation held MO reference missing '+k)
  if settle_expiry and q['days']==0:
   expiry.append({'date':snap['date'],'asset':'option','code':k,'quantity':-n,'price':q['settle'],'fee':n*2,'tag':'expiry_cash','phase':'expiry','asof':snap['asof']})
   s['cash']+=n*q['settle']*100-n*2;del s['options'][k]
 value=0
 for k,n in s['options'].items():
  q=snap['options'][k];price=q['close'] if q.get('close') and (q.get('volume') or snap.get('volume_basis','').startswith('opening_')) else q.get('settle')
  if price is None:raise ValueError('simulation MO mark missing '+k)
  value+=n*price*100
 s['equity']=s['cash']+value;s['date']=snap['date']
 if expiry:s['batches']=fifo(s.get('batches',{}),expiry)
 return s,expiry

def fifo(batches,trades):
 out=copy.deepcopy(batches)
 for t in trades:
  rows=out.setdefault(t['code'],[]);qty=t['quantity']
  if qty>0:rows.append({'date':t['date'],'qty':qty,'price':t['price'],'source':t['tag'],'asof':t.get('asof'),'phase':t.get('phase','legacy'),'signal_date':t.get('signal_date',t['date'])})
  else:
   left=-qty
   if sum(b['qty'] for b in rows)<left:raise ValueError('simulation FIFO oversell '+t['code'])
   while left:
    count=min(left,rows[0]['qty']);rows[0]['qty']-=count;left-=count
    if rows[0]['qty']==0:rows.pop(0)
  if not rows:out.pop(t['code'],None)
 return out

def event(sim,state,trades,phase,snap):
 sim['state']=state;sim['asof']=snap['asof'];sim['snapshot']=snap
 sim['events'].append({'date':snap['date'],'asof':snap['asof'],'phase':phase,'trades':trades,'equity':state['equity']})

def initialize(packet):
 if packet.get('simulation',{}).get('version')==VERSION:return False
 state=copy.deepcopy(packet['state'])
 packet['simulation']={'version':VERSION,'origin':'legacy_simulation_carry','origin_asof':state['date'],'state':state,'events':[], 'before_day':None,'preview_executed':None,'reviewed_date':None,'pending':None,'asof':packet['previous_signal']['asof'],'snapshot':copy.deepcopy(packet['previous_signal'])}
 packet['legacy_close_before_migration']=copy.deepcopy(packet.get('close'))
 packet['simulation_legacy_history']=copy.deepcopy(packet.get('history',[]))
 packet.setdefault('signal_history',[])
 return True

def record(state,snap,phase,variant=None):
 after,tr=step(state,snap,snap,snap['date'],False,settle_expiry=phase=='close',**(variant or {}))
 trades=tr['trades']
 for t in trades:t.update(signal_date=snap['date'],phase=phase,asof=snap['asof'])
 after['batches']=fifo(state.get('batches',{}),trades)
 return after,{**tr,'rule_version':version_for_day(snap['date']) if (variant or {}).get('d_protection_prior') is not None else RULE_VERSION,'snapshot':snap,'ic_target':after['futures'],'mo_target':after['options'],'delta_kind':snap['delta_kind'],'valid_for':snap['date'],'reference_time':snap['asof'],'phase':phase,'basis':'model_estimate','state_date':state['date'],'before_state':{'futures':copy.deepcopy(state['futures']),'options':copy.deepcopy(state['options'])},'order_note':'尾盘执行一次；收盘信号只复核，差额次日开盘校准'}

def preserve_signal_time(rec,previous,recomputed_at):
 """Keep the original displayed signal clock, not the strategy rebuild clock.
 published_at stays the factual generation time of this version for audit.
 Only an exact same phase/reference snapshot can donate a display timestamp.
 """
 rec['strategy_recomputed_at']=recomputed_at
 value=None
 if previous and previous.get('phase')==rec.get('phase') and previous.get('snapshot',{}).get('date')==rec.get('snapshot',{}).get('date') and (previous.get('reference_time') or previous.get('snapshot',{}).get('asof'))==(rec.get('reference_time') or rec.get('snapshot',{}).get('asof')):
  candidate=previous.get('display_published_at') if 'display_published_at' in previous else previous.get('published_at')
  try:
   stamp=dt.datetime.fromisoformat(candidate);reference=dt.datetime.fromisoformat(rec['reference_time'])
   if stamp.tzinfo is not None and reference.tzinfo is not None and stamp>=reference:value=candidate
  except (TypeError,ValueError,KeyError):pass
 rec['display_published_at']=value
 rec['display_time_basis']='original_signal' if value else 'original_signal_unavailable'
 if value:rec['display_time_source_rule_version']=previous.get('display_time_source_rule_version',previous.get('rule_version'))


def archive(packet,rec,phase):
 compact={k:copy.deepcopy(v) for k,v in rec.items() if k not in ('expected','before_state')}
 compact['snapshot_meta']={k:copy.deepcopy(rec['snapshot'].get(k)) for k in ('date','asof','index500','index1000','delta_kind','sources')}
 key=(rec['snapshot']['date'],phase)
 packet['signal_history']=[x for x in packet.get('signal_history',[]) if (x['snapshot_meta']['date'],x['phase'])!=key]+[compact]

def expire_open_residual(packet,day):
 """A frozen target belongs to one morning; record leftovers, never replay them at the close."""
 sim=packet['simulation'];pending=sim.get('pending')
 if not pending or pending['signal_date']>=day:return False
 sim['unfilled_open']={'date':day,'signal_date':pending['signal_date'],'reason':'opening_window_ended','status':copy.deepcopy(sim.get('correction_status')),
  'remaining':{key:{k:target.get(k,0)-actual.get(k,0) for k in sorted(set(target)|set(actual)) if target.get(k,0)!=actual.get(k,0)}
   for key,actual,target in [('ic',sim['state']['futures'],pending['ic_target']),('mo',sim['state']['options'],pending['mo_target'])]}}
 sim['pending']=None
 return True


def preview(packet,snap,holdings,published_at,variant=None):
 sim=packet['simulation'];day=snap['date']
 if sim['preview_executed']==day:return False
 if sim['reviewed_date'] and sim['reviewed_date']>=day:raise ValueError('cannot execute preview after close review')
 if sim.get('pending'):raise ValueError('previous correction unresolved; preview execution paused')
 before=copy.deepcopy(sim['state']);sim['before_day']={'date':day,'state':before}
 after,rec=record(before,snap,'preview',variant);rec['expected']=holdings(before,snap);rec['published_at']=published_at
 packet['preview']=rec;archive(packet,rec,'preview');event(sim,after,rec['trades'],'preview',snap);sim['preview_executed']=day
 return True

def import_saved_preview(packet,holdings):
 sim=packet['simulation'];r=packet.get('preview')
 if not r or not r.get('snapshot'):return False
 snap=r['snapshot'];day=snap['date']
 if day<=sim['state']['date'] or sim['preview_executed']==day:return False
 # Only a real archived quote can be imported; never invent old 14:45 data.
 if sim['state']['date']!=r.get('state_date'):return False
 return preview(packet,snap,holdings,r['published_at'])

def review(packet,snap,holdings,published_at,variant=None):
 sim=packet['simulation'];day=snap['date']
 if sim['reviewed_date']==day:return False
 if sim.get('pending'):raise ValueError('prior next-open correction must be processed before close review')
 before=sim['before_day']['state'] if sim.get('before_day',{} ) and sim['before_day']['date']==day else copy.deepcopy(sim['state'])
 _,rec=record(before,snap,'close',variant);rec['expected']=holdings(before,snap);rec['published_at']=published_at
 actual,expiry=mark(sim['state'],snap,True);actual['peak']=max(actual['peak'],actual['equity'])
 actual['rolling_exits']=sorted(set(actual.get('rolling_exits',[]))|set(rec.get('rolling_exits',[]))|{k for k in before['options'] if snap['options'][k]['days']<=CFG['put_roll']})
 event(sim,actual,expiry,'close_mark',snap)
 same=actual['futures']==rec['ic_target'] and actual['options']==rec['mo_target']
 rec['review']={'matches_preview_position':same,'preview_available':sim['preview_executed']==day,'execution':'review_only','correction_next_open':not same}
 packet['close']=rec;archive(packet,rec,'close');sim['reviewed_date']=day
 if not same:sim['pending']={'roll_transfer':copy.deepcopy(rec.get('roll_transfer')),'signal_date':day,'ic_target':copy.deepcopy(rec['ic_target']),'mo_target':copy.deepcopy(rec['mo_target']),'record':{k:rec[k] for k in ('a','b','c','d','cinfo','cool','d_pnl')}}
 return True

def correct(packet,snap,variant=None):
 """Frozen close target, opening reference fills only, reduced for capacity/risk.
 No new signal or option selection from future end-of-day data.
 """
 sim=packet['simulation'];pending=sim.get('pending')
 if not pending or snap['date']<=pending['signal_date']:return False
 # Work on a copy: missing prices must not partially mutate a frozen target.
 pending=copy.deepcopy(pending)
 if not policy(snap)['allowed']:
  # Cancel only blocked incremental Put buys; don't stall later IC/exit signals.
  current=sim['state']['options'];cancelled={k:n-current.get(k,0) for k,n in pending['mo_target'].items() if n>current.get(k,0)}
  if cancelled:
   sim['iv_cancelled_correction']={'date':snap['date'],'buys':cancelled,'reason':policy(snap)['reason']}
   for k in cancelled:
    if current.get(k,0):pending['mo_target'][k]=current[k]
    else:pending['mo_target'].pop(k,None)
 if any(x['phase']=='open_correction' and x['date']==snap['date'] for x in sim['events']) or sim.get('open_attempt_day')==snap['date']:return False
 for asset in ('futures','options'):
  for k in sim['state'][asset]:
   q=snap[asset].get(k)
   if not q or not q.get('close') or q['close']<=0:
    sim['correction_status']={'date':snap['date'],'complete':False,'blocked':[k+':missing_open']};return False
 s,_=mark(sim['state'],snap);trades=[];blocked=[]
 fee_policy=(variant or {}).get('fee_policy')
 ic_today=ic_opened_today(s,snap['date']) if fee_policy else {}
 usage=s.get('option_day_usage',{}) if s.get('option_day_usage',{}).get('date')==snap['date'] else {}
 used=dict(usage.get('contracts',{}));buy_used=usage.get('buy',0);sell_used=usage.get('sell',0)
 exits=set(s.get('rolling_exits',[]));exits.update(k for k in s['options'] if snap['options'][k]['days']<=CFG['put_roll']);s['rolling_exits']=sorted(exits)
 cancelled={k:n-s['options'].get(k,0) for k,n in pending['mo_target'].items() if k in exits and n>s['options'].get(k,0)}
 if cancelled:
  sim['rolling_cancelled_correction']={'date':snap['date'],'buys':cancelled,'reason':'滚动退出旧约不得重新补买'}
  for k in cancelled:
   if s['options'].get(k,0):pending['mo_target'][k]=s['options'][k]
   else:pending['mo_target'].pop(k,None)
 # Missing opening prices must not be used for marking or risk estimates.
 for asset,key in [('future','ic_target'),('option','mo_target')]:
  for k in pending[key]:
   q=snap['futures' if asset=='future' else 'options'].get(k)
   if not q or not q.get('close') or q['close']<=0:
    sim['correction_status']={'date':snap['date'],'complete':False,'blocked':[k+':missing_open']};return False
 sold_old={}
 def quote(asset,k):return snap['futures' if asset=='future' else 'options'].get(k)
 def fill(asset,k,dn):
  nonlocal buy_used,sell_used
  pack=s['futures' if asset=='future' else 'options'];q=quote(asset,k)
  if not q or not q.get('close') or q['close']<=0:blocked.append(k+':missing_open');return
  count=abs(dn)
  if asset=='option':
   buy_cap,sell_cap=(variant or {}).get('day_caps',(CFG['day_buy_lots'],CFG['day_sell_lots']))
   count=min(count,max(0,(buy_cap-buy_used) if dn>0 else (sell_cap-sell_used)),max(0,contract_capacity(q.get('volume'),q.get('prior_volume'))-used.get(k,0)))
  if dn<0:count=min(count,pack.get(k,0))
  if dn>0:
   if asset=='option' and k in exits:
    blocked.append(k+':rolling_no_rebuy');return
   if asset=='option' and any(old in exits for old in pack):
    bridge=pending.get('roll_transfer') or {}
    floor=(variant or {}).get('roll_cover_floor',CFG['roll_cover_floor'])
    if not floor or bridge.get('code')!=k or bridge.get('floor')!=floor or q['days']<=CFG['put_roll']:
     blocked.append(k+':rolling_old_not_closed');return
    nominal=sum(n*quote('future',code)['close']*200 for code,n in s['futures'].items())
    permitted,_,_=roll_bridge_size(pack,sold_old,snap['options'],k,snap['index1000'],nominal,floor)
    count=min(count,permitted,bridge['filled'])
    if not count:blocked.append(k+':rolling_transfer_unavailable');return
   if asset=='option' and not policy(snap)['allowed']:
    blocked.append(k+':iv_gate');return
   while count:
    new=copy.deepcopy(s);fp=new['futures' if asset=='future' else 'options'];fp[k]=fp.get(k,0)+count
    fee=trade_fee(asset,k,count,q['close'],ic_today,fee_policy);cash=s['cash']-fee-(count*q['close']*100 if asset=='option' else 0)
    fn=sum(n*quote('future',c)['close']*200 for c,n in new['futures'].items());ov=sum(n*quote('option',c)['close']*100 for c,n in new['options'].items());eq=cash+ov
    margin=sum(n*quote('future',c).get('settle',quote('future',c)['close'])*200*.15 for c,n in new['futures'].items())
    de=fn+sum(n*quote('option',c).get('delta',0)*snap['index1000']*100 for c,n in new['options'].items());og=sum(new['options'].values())*snap['index1000']*100
    if eq>0 and fn<=eq*2 and margin<=eq*.55 and cash-margin>=eq*.1 and cash-margin-fn*.1>=eq*.1 and ov<=eq*.2 and og<=eq*4 and abs(de)<=eq*2 and sum(new['futures'].values())<=10 and sum(new['options'].values())<=60:
     # The original option budget and per-IC reference-value limit remain active.
     if asset!='option' or (ov<=eq*.15 and ov<=sum(new['futures'].values())*220000):break
    count-=1
  if count<count_requested[0]:blocked.append(k+':capacity_or_risk')
  if not count:return
  qty=count if dn>0 else -count;fee=trade_fee(asset,k,qty,q['close'],ic_today,fee_policy)
  if fee_policy and asset=='future':book_ic_fill(ic_today,k,qty)
  s['cash']-=fee+(qty*q['close']*100 if asset=='option' else 0)
  if asset=='future':s['cumf']-=fee
  pack[k]=pack.get(k,0)+qty
  if not pack[k]:del pack[k]
  if asset=='option':
   if qty<0 and k in exits:sold_old[k]=sold_old.get(k,0)+count
   used[k]=used.get(k,0)+count;buy_used+=count if dn>0 else 0;sell_used+=count if dn<0 else 0
  trades.append({'date':snap['date'],'signal_date':pending['signal_date'],'asof':snap['asof'],'phase':'open_correction','asset':asset,'code':k,'quantity':qty,'price':q['close'],'fee':fee,'tag':'open_correction'})
 # Sells before buys and exact differences, never a second full target order.
 for sign in (-1,1):
  for asset,key,target_key in [('future','futures','ic_target'),('option','options','mo_target')]:
   for k in sorted(set(s[key])|set(pending[target_key])):
    gap=pending[target_key].get(k,0)-s[key].get(k,0)
    if gap*sign>0:count_requested=[abs(gap)];fill(asset,k,gap)
 if fee_policy:s['ic_day_open']={'date':snap['date'],'contracts':ic_today}
 s['option_day_usage']={'date':snap['date'],'buy':buy_used,'sell':sell_used,'contracts':used}
 s['batches']=fifo(s.get('batches',{}),trades);s['fprev']={k:snap['futures'][k]['close'] for k in s['futures']};s,_=mark(s,snap)
 for k in ('b','c','d','cinfo','cool'):s[k]=copy.deepcopy(pending['record'][k])
 event(sim,s,trades,'open_correction',snap)
 done=s['futures']==pending['ic_target'] and s['options']==pending['mo_target']
 sim['open_attempt_day']=snap['date']
 sim['open_reference']={'sources':copy.deepcopy(snap.get('sources')),'prior_volume_date':snap.get('prior_volume_date'),
  'option_quotes':{k:{f:q.get(f) for f in ('close','volume','prior_volume','quote_time')} for k,q in snap['options'].items() if q.get('quote_time')}}
 sim['correction_status']={'date':snap['date'],'complete':done,'blocked':blocked}
 sim['pending']=None if done else pending
 return True
