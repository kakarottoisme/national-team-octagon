"""Collect dated IC/MO snapshots and advance the isolated research model account.
Only data/ic_mo_strategy.json is written. Existing IC history and member modules untouched.
"""
import argparse,copy,csv,datetime as dt,hashlib,http.client,io,json,math,re,sys,time,urllib.error,urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from market_calendar import TZ,is_trading_day
from backend_io import write_json_atomic
import ic_strategy as legacy
from ic_mo_fees import fee_variant
from ic_mo_engine import step,replay_costs,implied_put_delta,CFG
from ic_mo_iv import atm_proxy,policy,RULE_VERSION,D_PROTECTION_RULE_VERSION,CURRENT_RULE_VERSION,EFFECTIVE_DATE
import ic_mo_simulation as simulation
import ic_mo_forward_watch as forward_watch
from ic_mo_history import append_live
ROOT=Path(__file__).resolve().parent
CSV_URL='http://www.cffex.com.cn/sj/hqsj/rtj/{ym}/{dd}/{ymd}_1.csv'
INDEX1000=legacy.INDEX_URL.replace('sh000905','sh000852')
UA={'User-Agent':'Mozilla/5.0','Referer':'https://finance.sina.com.cn/'}
LIVE_URL='https://hq.sinajs.cn/list='
MO_BATCH_SIZE=25
MO_BATCH_TIMEOUT=5
PREVIEW_START=dt.time(14,43) # 14:40+ source quotes; advice around 14:45, no artificial timestamps.
PREVIEW_REFERENCE_START=dt.time(14,40)
PREVIEW_END=dt.time(15,0)
PREVIEW_SCHEDULE='30 6 * * 1-5'
PREVIEW_FALLBACK_SCHEDULES={'41 6 * * 1-5','48 6 * * 1-5'}
OPEN_SCHEDULE='31,35,40 1 * * 1-5'
CLOSE_SCHEDULES={'30-55/5 8 * * 1-5','0-15/5 9 * * 1-5','45 9 * * 1-5','15,45 10-15 * * 1-5'}
CLOSE_SCHEDULE_START=dt.time(16,30)

def event_recovery_mode(now):
 # Independent completion event, not a relabelled delayed scheduled preview.
 if not is_trading_day(now.date()):return None
 if dt.time(14,30)<=now.time()<PREVIEW_END:return 'preview'
 if CLOSE_SCHEDULE_START<=now.time()<=dt.time(23,59,59):return 'close'
 return None


def workflow_mode(requested,schedule,now):
 # The triggering node, never the delayed runner hour, owns scheduled intent.
 if requested in ('preview','close','open'):return requested
 if schedule:
  if schedule==PREVIEW_SCHEDULE or schedule in PREVIEW_FALLBACK_SCHEDULES:return 'preview'
  if schedule==OPEN_SCHEDULE:return 'open'
  if schedule in CLOSE_SCHEDULES:return 'close'
  raise ValueError('unknown combination schedule; no mode substitution')
 return 'open' if now.hour==9 else 'preview' if now.hour==14 else 'close'

OFFICIAL_RETRY_DELAY=30
OFFICIAL_COLUMNS={'合约代码','今收盘','今结算','Delta'}

class OfficialCSVNotReady(ValueError):pass

def official_text(raw):
 try:return raw.decode('utf-8-sig')
 except UnicodeDecodeError:return raw.decode('gb18030')

def official_reader(raw):
 # Support a UTF-8 BOM or surrounding header spaces without accepting missing columns.
 text=official_text(raw)
 rows=csv.DictReader(io.StringIO(text))
 fields=[f.strip().lstrip('\ufeff') for f in (rows.fieldnames or [])]
 if not OFFICIAL_COLUMNS<=set(fields):
  kind='empty' if not text.strip() else 'html' if re.match(r'\s*<(?:!doctype|html|head|body)',text,re.I) else 'invalid_header'
  missing=sorted(OFFICIAL_COLUMNS-set(fields))
  raise OfficialCSVNotReady('官方 CSV 未就绪或表头无效：'+kind+'；缺少 '+','.join(missing))
 if len(fields)!=len(set(fields)):raise ValueError('官方 CSV 表头重复')
 rows.fieldnames=fields
 return rows

def official_response(url):
 with urllib.request.urlopen(urllib.request.Request(url,headers={**UA,'Cache-Control':'no-cache'}),timeout=18) as r:
  return r.read(),{'status':r.status,'content_type':r.headers.get('Content-Type'),'last_modified':r.headers.get('Last-Modified'),'url':r.geturl()}

def fetch_official_snapshot(url,date,idx500,idx1000,ma,*,get=None,sleep=None,attempts=2):
 sleep=sleep or time.sleep
 for attempt in range(1,attempts+1):
  meta={'url':url,'data_date':date,'attempt':attempt}
  try:
   if get is None:raw,details=official_response(url);meta.update(details)
   else:raw=get(url)
   meta.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),collected_at=dt.datetime.now(TZ).isoformat(timespec='seconds'),header_preview=official_text(raw).splitlines()[0][:160] if raw.strip() else '')
   rows=official_reader(raw);meta['header']=rows.fieldnames
   snap=csv_snapshot(raw,date,idx500,idx1000,ma)
   print(json.dumps({'event':'official_csv_ready',**meta},ensure_ascii=False),file=sys.stderr,flush=True)
   return raw,snap,meta
  except (OSError,http.client.HTTPException,ValueError) as exc:
   retryable=isinstance(exc,(OSError,http.client.HTTPException,OfficialCSVNotReady))
   if isinstance(exc,urllib.error.HTTPError):meta['status']=exc.code;retryable=exc.code in (404,408,429) or 500<=exc.code<600
   retry=retryable and attempt<attempts
   meta.update(reason=str(exc),retry=retry,retry_delay_seconds=OFFICIAL_RETRY_DELAY if retry else 0)
   print(json.dumps({'event':'official_csv_unavailable' if retryable else 'official_csv_invalid',**meta},ensure_ascii=False),file=sys.stderr,flush=True)
   if not retry:
    label='官方 CSV 未就绪/读取失败' if retryable else '官方 CSV 数据校验失败'
    raise ValueError(f'{label}（{date}，第 {attempt} 次）：{exc}') from exc
   sleep(OFFICIAL_RETRY_DELAY)

def fetch(url,*,timeout=18):
 with urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=timeout) as r:return r.read()
def positive(x):return isinstance(x,(int,float)) and math.isfinite(x) and x>0

def csv_snapshot(raw,date,idx500,idx1000,ma):
 rows=official_reader(raw)
 futures={};options={};hol=legacy.FUTURE_HOLIDAYS
 for r in rows:
  code=r['合约代码'].strip();opt=re.fullmatch(r'MO(\d{2})(\d{2})-P-(\d+)',code);ft=re.fullmatch(r'IC(\d{2})(\d{2})',code)
  if not opt and not ft:continue
  def number(k):
   x=r.get(k,'').strip();return None if x.lower() in ('','--','-','null','nan') else float(x)
  q={k:number(v) for k,v in [('open','今开盘'),('high','最高价'),('low','最低价'),('close','今收盘'),('settle','今结算'),('prev_settle','前结算'),('volume','成交量'),('oi','持仓量'),('delta','Delta')]}
  if not positive(q['settle']) and q['settle']!=0:raise ValueError('官方结算缺失')
  if q['volume'] is None or q['volume']<0 or q['oi'] is None or q['oi']<0:raise ValueError('官方量仓缺失')
  m=opt or ft;expiry=legacy.last_trade_day(2000+int(m[1]),int(m[2]),hol)
  q.update(expiry=expiry.isoformat(),days=(expiry-dt.date.fromisoformat(date)).days)
  if ft:
   if not positive(q['close']):raise ValueError('IC 收盘缺失')
   futures[code]=q
  else:
   if q['delta'] is None or not -1<=q['delta']<=0:continue
   q['strike']=float(m[3]);options[code]=q
 if len(futures)!=4 or not options:raise ValueError('官方四合约或 MO Put 链不完整')
 return {'date':date,'asof':date+'T15:00:00+08:00','index500':idx500,'index1000':idx1000,'ma250':ma,'futures':futures,'options':options,'delta_kind':'official','sources':[],'atm_iv':official_iv(raw,date,idx1000)}

def official_iv(raw,date,spot):
 chain={}
 for r in official_reader(raw):
  code=r['合约代码'].strip();m=re.fullmatch(r'MO(\d{2})(\d{2})-[CP]-(\d+)',code)
  if not m:continue
  expiry=legacy.last_trade_day(2000+int(m[1]),int(m[2]),legacy.FUTURE_HOLIDAYS)
  try:price=float(r['今结算'])
  except (ValueError,TypeError):continue
  chain[code]={'strike':float(m[3]),'days':(expiry-dt.date.fromisoformat(date)).days,'settle':price}
 out=atm_proxy(chain,spot,'settle');out.update(data_date=date,asof=date+'T15:00:00+08:00',source_kind='official_settlement_estimate')
 return out


def index_series(raw):
 rows=legacy.parse_jsonp_array(raw.decode('utf8','replace'));out={}
 for r in rows:
  if isinstance(r,dict) and 'day' in r and 'close' in r:
   price=round(float(r['close']),3)
   if not positive(price):raise ValueError('index nonpositive')
   date=r['day'][:10]
   if date in out:raise ValueError('duplicate index date')
   out[date]=price
 return out

def next_session(day):
 d=day+dt.timedelta(days=1)
 for _ in range(365):
  if is_trading_day(d):return d
  d+=dt.timedelta(days=1)
 raise ValueError('next trading date unknown')
def completed_day(now):
 d=now.date() if now.time()>=dt.time(15,30) else now.date()-dt.timedelta(days=1)
 for _ in range(370):
  if is_trading_day(d):return d
  d-=dt.timedelta(days=1)
 raise ValueError('completed trading date unknown')

def quote_parse(raw,symbol):
 txt=raw.decode('gb18030','replace');m=re.search(r'var hq_str_'+re.escape(symbol)+r'="([^"]*)";',txt)
 if not m or not m[1]:raise ValueError('quote missing '+symbol)
 return m[1].split(',')

def fetch_mo_batch(syms,batch,total,get):
 symbols=list(syms.values());url=LIVE_URL+','.join(symbols)
 label=f'MO 行情批次 {batch}/{total}（{len(symbols)} 个，{next(iter(syms))} 至 {next(reversed(syms))}）'
 for attempt in (1,2):
  try:
   raw=get(url,timeout=MO_BATCH_TIMEOUT)
   if not any(('var hq_str_'+s+'="').encode('ascii') in raw for s in symbols):
    raise ValueError('响应缺少本批行情记录')
   return raw
  except (OSError,http.client.HTTPException,ValueError) as exc:
   if isinstance(exc,urllib.error.HTTPError):
    detail=f'HTTP {exc.code}';retryable=exc.code in (408,429) or 500<=exc.code<600
   elif isinstance(exc,urllib.error.URLError):
    detail=f'{type(exc.reason).__name__}: {exc.reason}';retryable=True
   else:
    detail=f'{type(exc).__name__}: {exc}';retryable=True
   retry=retryable and attempt==1
   message=f'{label} 第 {attempt} 次失败：{detail}'
   print(message+('；仅重试本批' if retry else '；停止盘中采集'),file=sys.stderr,flush=True)
   if not retry:raise ValueError(message) from exc
   time.sleep(.5)

def live_atm_iv(base,index,now,get,clock=None):
 chain={};codes=set()
 for code,q in base['options'].items():
  days=(dt.date.fromisoformat(q['expiry'])-now.date()).days
  if 15<=days<=60 and abs(q['strike']/index-1)<.12:
   codes.add(code);codes.add(code[:7]+'C'+code[8:])
 seq=sorted(codes);groups=[];sources=[]
 for start in range(0,len(seq),MO_BATCH_SIZE):
  keys=seq[start:start+MO_BATCH_SIZE];syms={k:'P_OP_'+k[:2].lower()+k[2:6]+k[7]+k[9:] for k in keys}
  raw=fetch_mo_batch(syms,start//MO_BATCH_SIZE+1,(len(seq)+24)//25,get);groups.append((syms,raw));sources.append({'url':LIVE_URL+','.join(syms.values()),'sha256':hashlib.sha256(raw).hexdigest()})
 end=clock() if clock else now
 if end.date()!=now.date() or not PREVIEW_START<=end.time()<PREVIEW_END:raise ValueError('隐波采集超出尾盘窗口')
 for syms,raw in groups:
  for code,sym in syms.items():
   try:
    arr=quote_parse(raw,sym);stamp=dt.datetime.fromisoformat(arr[32]).replace(tzinfo=TZ)
    if stamp.date()!=end.date() or not -10<=(end-stamp).total_seconds()<=180:continue
    q=base['options'].get(code) or base['options'][code[:7]+'P'+code[8:]]
    bid,ask,last=map(float,[arr[1],arr[3],arr[2]])
    if not positive(bid) or not positive(ask) or bid>ask or not positive(last):continue
    chain[code]={'strike':q['strike'],'days':(dt.date.fromisoformat(q['expiry'])-end.date()).days,'bid':bid,'ask':ask,'last':last,'quote_time':stamp.isoformat()}
   except (ValueError,IndexError,KeyError):continue
 iv=atm_proxy(chain,index,'mid');check=atm_proxy(chain,index,'last');iv.update(last_price_crosscheck=check,data_date=end.date().isoformat(),asof=end.isoformat(timespec='seconds'),source_kind='intraday_mid_estimate',sources=sources)
 iv['crosscheck_disagrees']=iv['value'] is None or check['value'] is None or (iv['value']<.30)!=(check['value']<.30)
 iv['quotes']={k:chain[k] for k in set(iv.get('contracts',[]))|set(check.get('contracts',[]))}
 return iv,end


def bind_prior_volume(snap,base):
 """Bind to yesterday's *volume*, never yesterday's own prior_volume or today's volume."""
 prior=base.get('date')
 valid=bool(prior and base.get('delta_kind')=='official' and next_session(dt.date.fromisoformat(prior)).isoformat()==snap['date'])
 if not valid:raise ValueError('volume base is not the immediately preceding official session')
 for k,q in snap['options'].items():
  vol=base['options'].get(k,{}).get('volume');q['prior_volume']=vol if type(vol) in (int,float) and math.isfinite(vol) and vol>=0 else None
 snap['prior_volume_date']=prior
 return snap


def preview_ic_contracts(previous,day):
 # Delivery-day quotes remain eligible. On the next session rebuild the front two
 # months and the two following quarter months; a new code still needs a fresh quote.
 valid={k:q for k,q in previous.items() if dt.date.fromisoformat(q['expiry'])>=day}
 if not previous:raise ValueError('缺少 IC 合约清单')
 if len(valid)==len(previous):return valid
 months=[]
 for i in range(14):
  y,m=legacy.add_months(day.year,day.month,i);exp=legacy.last_trade_day(y,m,legacy.FUTURE_HOLIDAYS)
  if exp>=day and (len(months)<2 or m in (3,6,9,12)):months.append((legacy.contract_code(y,m),exp))
  if len(months)==4:break
 if len(months)!=4 or not set(valid)<=set(k for k,_ in months):raise ValueError('IC 挂牌月份校验失败')
 return {k:valid.get(k,{'expiry':exp.isoformat()}) for k,exp in months}

def live_snapshot(base,now,*,get=None,clock=None):
 get=get or fetch
 date=now.date().isoformat();ic=preview_ic_contracts(base['futures'],now.date());codes=sorted(ic)
 raw=get(LIVE_URL+'sh000905,sh000852,'+','.join('nf_'+k for k in codes));indices={}
 selected=[k for k,q in base['options'].items() if dt.date.fromisoformat(q['expiry'])>=now.date()];options={};groups=[]
 total=(len(selected)+MO_BATCH_SIZE-1)//MO_BATCH_SIZE
 for start in range(0,len(selected),MO_BATCH_SIZE):
  keys=selected[start:start+MO_BATCH_SIZE]
  syms={k:'P_OP_'+k[:2].lower()+k[2:6]+k[7]+k[9:] for k in keys}
  groups.append((syms,fetch_mo_batch(syms,start//MO_BATCH_SIZE+1,total,get)))
 # Measure freshness when all batches have arrived, including any retry delay.
 now=clock() if clock else now
 if now.date().isoformat()!=date or not PREVIEW_START<=now.time()<PREVIEW_END:raise ValueError('盘中采集结束已超出有效窗口')
 def fresh(timestamp):
  stamp=dt.datetime.fromisoformat(timestamp).replace(tzinfo=TZ)
  if stamp.time()<PREVIEW_REFERENCE_START:raise ValueError('盘中参考行情早于14:40 '+timestamp)
  if stamp.date()!=now.date() or not -10<=(now-stamp).total_seconds()<=180:raise ValueError('盘中报价过时 '+timestamp)
  return stamp
 stamps=[]
 for sym,key in [('sh000905','index500'),('sh000852','index1000')]:
  arr=quote_parse(raw,sym);stamps.append(fresh(arr[30]+' '+arr[31]));indices[key]=round(float(arr[3]),3)
 futures={}
 for k in codes:
  arr=quote_parse(raw,'nf_'+k);i=next(i for i,v in enumerate(arr) if re.fullmatch(r'\d{4}-\d{2}-\d{2}',v));stamps.append(fresh(arr[i]+' '+arr[i+1]));q=copy.deepcopy(ic[k]);q['days']=(dt.date.fromisoformat(q['expiry'])-now.date()).days;q['close']=float(arr[3]);
  if k not in base['futures']:
   # Newly listed IC: the feed's reference settlement is the listing base price,
   # not a fabricated prior official close. Keep it separate from actual trades.
   q.update(open=float(arr[0]),high=float(arr[1]),low=float(arr[2]),volume=float(arr[4]),oi=float(arr[6]),settle=float(arr[14]),prev_settle=float(arr[14]),delta=None)
   if not positive(q['settle']) or not positive(q['volume']) or not positive(q['oi']):raise ValueError('新挂牌 IC 报价无效 '+k)
  futures[k]=q
 if not all(positive(v) for v in indices.values()) or not all(positive(v['close']) for v in futures.values()):raise ValueError('bad live underlying')
 for syms,raw in groups:
  for k,sym in syms.items():
   try:
    arr=quote_parse(raw,sym);stamp=fresh(arr[32]);q=copy.deepcopy(base['options'][k]);q['days']=(dt.date.fromisoformat(q['expiry'])-now.date()).days;q['close']=float(arr[2]);q['volume']=float(arr[41]);q['oi']=float(arr[5]);q['delta']=implied_put_delta(indices['index1000'],q['strike'],q['days'],q['close']);q['quote_time']=stamp.isoformat();q['delta_kind']='implied-intraday'
    if q['delta'] is None or not positive(q['close']):continue
    if not math.isfinite(q['volume']) or q['volume']<0:continue
    options[k]=q;stamps.append(stamp)
   except (ValueError,IndexError):continue
 if not options:raise ValueError('no verified dated live MO options')
 extra={}
 if date>=EFFECTIVE_DATE:
  iv,end=live_atm_iv(base,indices['index1000'],now,get,clock)
  if (end-min(stamps)).total_seconds()>180:raise ValueError('隐波完成时基础报价已过时')
  now=end;extra={'atm_iv':iv}
 snap={'date':date,'asof':min(stamps).isoformat(timespec='seconds'),**indices,'ma250':None,'futures':futures,'options':options,'delta_kind':'implied-intraday','sources':[{'url':'https://hq.sinajs.cn/','collected_at':now.isoformat(timespec='seconds')} ],**extra}
 return bind_prior_volume(snap,base)

def holdings(state,snap):
 batches=state.get('batches',{});out={'ic':[],'mo':[]};fn=0;on=0
 for kind,pack in [('ic',state['futures']),('mo',state['options'])]:
  for code,qty in pack.items():
   qs=snap['futures' if kind=='ic' else 'options'];q=qs.get(code);bs=copy.deepcopy(batches.get(code,[]));costKnown=sum(b['qty'] for b in bs)==qty and all(positive(b['price']) for b in bs)
   avg=sum(b['qty']*b['price'] for b in bs)/qty if costKnown and qty else None;mark=(q['close'] if positive(q['close']) and q['volume'] else q['settle']) if q else None
   mult=200 if kind=='ic' else 100;pnl=(mark-avg)*qty*mult if mark is not None and avg is not None else None
   item={'code':code,'qty':qty,'average':avg,'mark':mark,'cost_known':costKnown,'unrealized':pnl,'batches':bs,'days':q['days'] if q else None,'expiry':q['expiry'] if q else None,'last_change':bs[-1]['date'] if bs else None,'delta':q.get('delta') if q else None}
   if kind=='ic':item['margin']=qty*mark*200*.15 if mark is not None else None;fn+=qty*mark*200 if mark is not None else 0
   else:item['value']=qty*mark*100 if mark is not None else None;on+=qty*abs(q['delta'])*snap['index1000']*100 if q and q['delta'] is not None else 0
   out[kind].append(item)
 out['coverage']=on/fn if fn else None;out['state_date']=state['date'];out['asof']=snap['asof'];return out

def recommendation(state,snap):
 nex=dt.date.fromisoformat(snap['date']) if snap['delta_kind']=='implied-intraday' else next_session(dt.date.fromisoformat(snap['date']));s,tr=step(state,snap,snap,nex.isoformat(),False)
 # The planning step must not re-mark today's carried futures twice; state is already marked at snapshot close.
 pi=tr['put'];code=tr['ic_code'];q=snap['futures'].get(code);batches=state.get('batches',{})
 return {**tr,'ic_target':s['futures'],'mo_target':s['options'],'delta_kind':snap['delta_kind'],'snapshot':snap,'expected':holdings(state,snap),'valid_for':nex.isoformat(),'basis':'model_estimate','rule_version':RULE_VERSION,'order_note':'相对当前连续执行账本的建议，实际执行以保存的有效快照与成交约束为准','state_date':state['date']}

def opening_snapshot(base,day,*,official=None,get=None,now=None,option_codes=None):
 """Opening price with live cumulative volume as seen at the correction, not final daily volume."""
 get=get or fetch;ds=day.isoformat();prices={};volumes={};stamps={};sources=[]
 if official is not None:
  for asset in ('futures','options'):
   for k,q in official[asset].items():prices[k]=q.get('open')
  sources=official.get('sources',[])
 else:
  codes=set(base['futures'])|(set(base['options']) if option_codes is None else set(option_codes))
  syms={k:'nf_'+k if k.startswith('IC') else 'P_OP_'+k[:2].lower()+k[2:6]+k[7]+k[9:] for k in sorted(codes)}
  for start in range(0,len(syms),MO_BATCH_SIZE):
   group=dict(list(syms.items())[start:start+MO_BATCH_SIZE]);url=LIVE_URL+','.join(group.values());raw=get(url)
   sources.append({'url':url,'sha256':hashlib.sha256(raw).hexdigest()})
   for k,sym in group.items():
    try:
     arr=quote_parse(raw,sym)
     if k.startswith('IC'):
      i=next(i for i,v in enumerate(arr) if re.fullmatch(r'\d{4}-\d{2}-\d{2}',v));stamp=dt.datetime.fromisoformat(arr[i]+'T'+arr[i+1]).replace(tzinfo=TZ);price=float(arr[0])
     else:stamp=dt.datetime.fromisoformat(arr[32]).replace(tzinfo=TZ);price=float(arr[9])
     if stamp.date()!=day or stamp.time()<dt.time(9,30) or now and not -10<=(now-stamp).total_seconds()<=180:continue
     if positive(price):prices[k]=price;stamps[k]=stamp.isoformat()
     if not k.startswith('IC'):volumes[k]=float(arr[41])
    except (ValueError,IndexError,StopIteration):continue
 snap=copy.deepcopy(base);snap.update(date=ds,asof=ds+'T09:30:00+08:00',delta_kind='previous-close-estimate',sources=sources,volume_basis='opening_live_cumulative' if official is None else 'opening_volume_unavailable')
 for asset in ('futures','options'):
  for k,q in snap[asset].items():
   q['close']=prices.get(k) or 0.;q['days']=(dt.date.fromisoformat(q['expiry'])-day).days
   if asset=='options':
    volume=volumes.get(k);q['volume']=volume if type(volume) in (int,float) and math.isfinite(volume) and volume>=0 else None
    q['quote_time']=stamps.get(k)
 return bind_prior_volume(snap,base)

def enrich_record(rec,state,snap):
 rec['expected']=holdings(state,snap)
 return rec

def activate_rule(packet,now,get=None):
 if (packet.get('policy') or {}).get('version')==RULE_VERSION:return False
 if RULE_VERSION!='45d-otm5-delta75-Atail2-IV30':raise ValueError('必须先完整迁移现行策略历史与执行仓，不得仅改策略标签')
 snap=packet['previous_signal'];date=snap['date'];ymd=date.replace('-','');url=CSV_URL.format(ym=ymd[:6],dd=ymd[6:],ymd=ymd)
 raw,check,meta=fetch_official_snapshot(url,date,snap['index500'],snap['index1000'],snap['ma250'],get=get)
 for asset in ('futures','options'):
  for code,q in snap[asset].items():
   if code not in check[asset] or any(q.get(k)!=check[asset][code].get(k) for k in ('close','settle','delta','volume','oi')):raise ValueError('已发布官方行情有变，停止规则迁移')
 iv=check['atm_iv'];iv['sources']=[{'url':url,'sha256':meta['sha256']}]
 if iv['value'] is None:raise ValueError('缺少官方近ATM隐波，暂不上线门槛')
 packet['previous_signal']['atm_iv']=iv
 packet['policy']={'version':RULE_VERSION,'effective_date':EFFECTIVE_DATE,'authorized_at':now.isoformat(timespec='seconds'),'iv_threshold':.30,'exemptions':'none','reference':iv,'note':'从下个有效执行时点应用；不重算旧信号/旧持仓/历史；IV门槛仅限制买入，退出不限'}
 packet['rule_version']=RULE_VERSION
 return True


def close_target_day(now, requested=None):
 """The newest eligible official close, not a late runner's calendar date."""
 now=now.astimezone(TZ)
 # Before 16:30, even today's completed market session is not eligible yet.
 end=now if now.time()>=CLOSE_SCHEDULE_START else now.replace(hour=0,minute=0,second=0,microsecond=0)
 eligible=completed_day(end)
 if requested is None:return eligible
 if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',requested):raise ValueError('invalid close business date')
 day=dt.date.fromisoformat(requested)
 if day>eligible or not is_trading_day(day):raise ValueError('close business date not eligible')
 return day


def run(root,mode,now=None,get=None,*,target_day=None):
 fixed_now=now is not None;custom_get=get;get=get or fetch
 now=(now or dt.datetime.now(TZ)).astimezone(TZ);target=Path(root)/'data/ic_mo_strategy.json';rawold=target.read_bytes();packet=json.loads(rawold);state=packet['state'];date=(close_target_day(now,target_day) if mode=='close' else completed_day(now)).isoformat();changed=False
 if target_day is not None and mode!='close':raise ValueError('business date is only for close')
 expected_rule=(CURRENT_RULE_VERSION if packet.get('rolln6_transition')
               else D_PROTECTION_RULE_VERSION if packet.get('d_protection_transition') else RULE_VERSION)
 if packet.get('rule_version')!=expected_rule:raise ValueError('策略数据版本与引擎不一致；先执行对应版本迁移，不得混跑')
 if mode=='preview' and (not is_trading_day(now.date()) or not PREVIEW_START<=now.time()<PREVIEW_END):return {'state':'skip_window'}
 if mode=='open' and (not is_trading_day(now.date()) or not dt.time(9,30)<=now.time()<dt.time(10,0)):return {'state':'skip_window'}
 if mode not in ('preview','close','open','migrate','policy','watch-init'):raise ValueError('unsupported IC/MO mode')
 if simulation.initialize(packet):
  # Keep the old daily research state/history intact as a migration origin.
  snap=packet['previous_signal'];_,rec=simulation.record(state,snap,'close');rec['published_at']=packet.get('close',{}).get('published_at',now.isoformat(timespec='seconds'));rec['expected']=holdings(state,snap)
  rec['review']={'execution':'migration_reference_only','correction_next_open':False};packet['close']=rec;simulation.archive(packet,rec,'close');packet['simulation']['reviewed_date']=snap['date'];changed=True
  simulation.import_saved_preview(packet,holdings)
 sim=packet['simulation']
 if (mode=='preview' and (packet.get('preview') or {}).get('snapshot',{}).get('date')!=now.date().isoformat()) or (mode=='close' and state['date']<date):
  changed=simulation.enable_close_ledger(packet) or changed
 if mode=='policy':changed=activate_rule(packet,now,custom_get) or changed
 if mode=='watch-init':
  if not forward_watch.initialize(packet) and forward_watch.KEY not in packet:raise ValueError('forward comparison requires a reviewed official seed with no pending correction')
  changed=forward_watch.KEY not in json.loads(rawold) or changed
 if mode=='open':
  ds=now.date().isoformat();codes,observe=forward_watch.opening_codes(packet,ds)
  if observe:
   snap=opening_snapshot(packet['previous_signal'],now.date(),get=get,now=now,option_codes=codes)
   changed=forward_watch.apply(packet,snap,'open',holdings,now.isoformat(timespec='seconds')) or changed
 elif mode not in ('migrate','policy','watch-init') and state['date']<date:
  with ThreadPoolExecutor(max_workers=2) as pool:r0,r1=list(pool.map(get,[legacy.INDEX_URL,INDEX1000]))
  ix=index_series(r0);im=index_series(r1);hist={v['date']:v['close'] for v in packet['index_history']};hist.update({d:p for d,p in ix.items() if d<=date})
  day=dt.date.fromisoformat(state['date'])+dt.timedelta(days=1)
  while day.isoformat()<=date:
   ds=day.isoformat()
   if is_trading_day(day):
    if ds not in ix or ds not in im:raise ValueError('index not updated '+ds)
    prices=[hist[d] for d in sorted(hist) if d<=ds][-250:]
    if len(prices)<250:raise ValueError('MA250 data insufficient')
    ymd=ds.replace('-','');u=CSV_URL.format(ym=ymd[:6],dd=ymd[6:],ymd=ymd)
    raw,snap,meta=fetch_official_snapshot(u,ds,ix[ds],im[ds],math.fsum(prices)/250,get=custom_get,attempts=1 if mode=='close' else 2)
    snap['sources']=[{'url':u,'sha256':hashlib.sha256(raw).hexdigest(),**{k:meta[k] for k in ('collected_at','status','content_type','last_modified') if k in meta}},{'url':legacy.INDEX_URL,'sha256':hashlib.sha256(r0).hexdigest()},{'url':INDEX1000,'sha256':hashlib.sha256(r1).hexdigest()}]
    bind_prior_volume(snap,packet['previous_signal'])
    # Keep the legacy next-session reference track separate from the main close ledger.
    new,tr=step(state,packet['previous_signal'],snap,ds,iv_gate=True,**fee_variant(ds));new['batches']=replay_costs(state.get('batches',{}),tr['trades']);state=new;packet['state']=new;packet['previous_signal']=snap;packet['history']=(packet['history']+[{'date':ds,'trades':tr['trades']}])[-90:];packet['index_history']=[{'date':d,'close':hist[d]} for d in sorted(hist) if d<=ds][-251:]
    stamp=now.isoformat(timespec='seconds');simulation.book_close(packet,snap,holdings,stamp,fee_variant(ds));forward_watch.apply(packet,snap,'close',holdings,stamp);append_live(packet,snap);packet['latest']=ds;changed=True
   day+=dt.timedelta(days=1)
 if mode=='preview':
  if now.date().isoformat() in (sim.get('preview_executed'),sim.get('preview_saved')):
   if not changed:return {'state':'already_current','date':now.date().isoformat(),'mode':mode}
  else:
   if packet['state']['date']!=completed_day(now).isoformat():raise ValueError('previous close gap')
   snap=live_snapshot(packet['previous_signal'],now,get=get,clock=None if fixed_now else lambda:dt.datetime.now(TZ));history=packet['index_history'];snap['ma250']=(sum(x['close'] for x in history[-249:])+snap['index500'])/250
   if any(k not in snap['options'] for k in sim['state']['options']):raise ValueError('held MO live quote unavailable')
   if not fixed_now:now=dt.datetime.fromisoformat(snap['sources'][0]['collected_at'])
   stamp=now.isoformat(timespec='seconds');changed=simulation.save_preview(packet,snap,holdings,stamp,fee_variant(snap['date'])) or changed
   changed=forward_watch.apply(packet,snap,'preview',holdings,stamp) or changed
 if not changed:return {'state':'already_current','date':date,'mode':mode}
 if mode!='watch-init':
  packet['simulation']['holdings']=holdings(sim['state'],sim['snapshot']);packet['updated']=now.isoformat(timespec='seconds');packet['generation']=packet.get('generation',0)+1
 if target.read_bytes()!=rawold:raise ValueError('concurrent write')
 write_json_atomic(target,packet,ensure_ascii=False,separators=(',',':'),allow_nan=False)
 result={'state':'updated','date':now.date().isoformat() if mode=='preview' else packet.get('latest'),'mode':mode,'reference_time':packet['preview']['reference_time'] if mode=='preview' else sim.get('asof')}
 if watch:=packet.get(forward_watch.KEY):
  result['forward_watch']={k:watch[k] for k in ('valid_days','decision_days','ready_for_review','halted') if k in watch}
 return result

def main():
 p=argparse.ArgumentParser();p.add_argument('--mode',choices=['close','preview','open','migrate','policy','watch-init'],default='close');p.add_argument('--root',type=Path,default=ROOT);a=p.parse_args()
 started=dt.datetime.now(TZ);timer=time.monotonic()
 def log(stage,**kw):print(json.dumps({'event':stage,'mode':a.mode,'at':dt.datetime.now(TZ).isoformat(timespec='seconds'),'elapsed_seconds':round(time.monotonic()-timer,3),**kw},ensure_ascii=False),file=sys.stderr,flush=True)
 log('ic_mo_entered')
 try:r=run(a.root,a.mode);log('ic_mo_finished',result=r);print(json.dumps(r,ensure_ascii=False));return 0
 except Exception as e:log('ic_mo_failed',reason=str(e));print(json.dumps({'state':'failed_keep_previous','reason':str(e)},ensure_ascii=False));return 1
if __name__=='__main__':sys.exit(main())
