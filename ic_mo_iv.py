"""Near-30d ATM Call/Put Black76 IV proxy; never an official real-time IV."""
import math,re

STRATEGY_CODE='R7520'
PREVIOUS_RULE_VERSION='45d-otm5-delta95-Atail2-IV30-B10S20-RX'
PRIOR_C95_RULE_VERSION=PREVIOUS_RULE_VERSION+'-GROSS4-ENTRY'
RULE_VERSION='45d-otm5-delta75-Atail2-IV30-B10S20-RX-ROLL20-GROSS4-ENTRY-CFFEX'
ROLLN6_RULE_VERSION=RULE_VERSION+'-N6'
CURRENT_RULE_VERSION=ROLLN6_RULE_VERSION+'-D2-HEDGE20'
D_PROTECTION_RULE_VERSION=RULE_VERSION+'-D2-HEDGE20'
D_PROTECTION_EFFECTIVE='2026-12-09'
ROLLN6_EFFECTIVE='2026-12-25'


def version_for_day(day):
 if isinstance(day,str) and day>=ROLLN6_EFFECTIVE:return CURRENT_RULE_VERSION
 if isinstance(day,str) and day>=D_PROTECTION_EFFECTIVE:return D_PROTECTION_RULE_VERSION
 return RULE_VERSION


def record_version_matches(packet, version, day):
 chain=[]
 for key in ('d_protection_transition','rolln6_transition'):
  transition=packet.get(key) or {}
  if transition.get('effective_date') and transition.get('previous_rule'):
   chain.append((transition['effective_date'],transition['previous_rule']))
 if isinstance(day,str):
  for effective,previous in sorted(chain):
   if day<effective:return version==previous
 return version==packet.get('rule_version')
EFFECTIVE_DATE='2026-12-02'
THRESHOLD=.30


def black(f,k,t,v,cp):
 if min(f,k,t,v)<=0:return None
 N=lambda z:(1+math.erf(z/math.sqrt(2)))/2
 a=v*math.sqrt(t);d=math.log(f/k)/a+a/2;disc=math.exp(-.02*t)
 return disc*(f*N(d)-k*N(d-a)) if cp=='C' else disc*(k*N(a-d)-f*N(-d))


def implied(f,k,t,price,cp):
 if not isinstance(price,(float,int)) or not math.isfinite(price) or price<=0 or min(f,k,t)<=0:return None
 lo,hi=.001,3.
 if black(f,k,t,lo,cp)>=price or black(f,k,t,hi,cp)<=price:return None
 for _ in range(60):
  mid=(lo+hi)/2
  if black(f,k,t,mid,cp)>price:hi=mid
  else:lo=mid
 return (lo+hi)/2


def atm_proxy(chain,spot,kind='settle'):
 """Parity forward from spot-nearest same-month pair; closest30d/ATM pair mean.
 Matches the archived research definition, requiring both legs to be valid.
 """
 if not isinstance(spot,(float,int)) or not math.isfinite(spot) or spot<=0:return {'value':None,'kind':kind,'reason':'指数无效'}
 pairs={};infos={}
 for code,q in chain.items():
  if not re.fullmatch(r'MO\d{4}-[CP]-\d+',code) or not 15<=q['days']<=60:continue
  if kind=='mid':
   bid,ask=q.get('bid'),q.get('ask');px=(bid+ask)/2 if bid and ask and 0<bid<=ask else None
  else:px=q.get(kind)
  if not isinstance(px,(float,int)) or not math.isfinite(px) or px<=0:continue
  pairs.setdefault((code[2:6],q['strike']),{})[code[7]]=(code,px,q);infos[code]=q
 forwards={};ivs={}
 for ym in sorted({y for y,k in pairs}):
  eligible=[(abs(k/spot-1),k,p) for (y,k),p in pairs.items() if y==ym and 'C' in p and 'P' in p]
  if not eligible:continue
  _,k,p=min(eligible,key=lambda z:(z[0],z[1]));t=p['C'][2]['days']/365;f=k+math.exp(.02*t)*(p['C'][1]-p['P'][1])
  if not .7*spot<f<1.3*spot:continue
  forwards[ym]=f
  for (y,K),qs in pairs.items():
   if y!=ym:continue
   for cp,(code,px,q) in qs.items():
    value=implied(f,K,q['days']/365,px,cp)
    if value is not None:ivs[code]=value
 atms=sorted((abs(q['days']-30),abs(q['strike']/forwards.get(code[2:6],spot)-1),code) for code,q in infos.items() if code in ivs and abs(q['strike']/spot-1)<.06)
 if not atms:return {'value':None,'kind':kind,'reason':'缺少有效近ATM双腿隐波'}
 code=atms[0][-1];other=code[:7]+('P' if code[7]=='C' else 'C')+code[8:]
 if other not in ivs:return {'value':None,'kind':kind,'reason':'近ATM配对不完整'}
 return {'value':(ivs[code]+ivs[other])/2,'kind':kind,'contracts':sorted([code,other]),'individual':{code:ivs[code],other:ivs[other]},'days':infos[code]['days'],'forward':forwards[code[2:6]],'model_rate':.02,'definition':'Black76；15–60日中最接近30日/ATM配对均值；非所选5%Put的单约IV'}


def policy(signal,enabled=None):
 active=signal.get('mo_iv_gate_enabled',signal.get('date','')>=EFFECTIVE_DATE) if enabled is None else enabled
 if not active:return {'enabled':False,'allowed':True,'threshold':THRESHOLD,'reason':None}
 iv=signal.get('atm_iv') or {};value=iv.get('value');valid=isinstance(value,(int,float)) and math.isfinite(value) and 0<value<3
 if not valid or iv.get('crosscheck_disagrees'):return {'enabled':True,'allowed':False,'threshold':THRESHOLD,'value':value if valid else None,'reason':'近ATM隐波缺失或双边/最新价方向不一致，暂停新增Put'}
 allowed=value<THRESHOLD
 return {'enabled':True,'allowed':allowed,'threshold':THRESHOLD,'value':value,'kind':iv.get('kind'),'reason':None if allowed else '近ATM隐波≥30%，暂停买入/补仓；减仓和退出照常'}
