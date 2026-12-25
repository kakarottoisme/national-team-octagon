/* Only the current-signal and estimated-holdings host. Member/ranking modules are untouched. */
(() => {
'use strict';
const host=document.getElementById('icDynamic'), stamp=document.getElementById('icmoStamp');let PACK=null,REC=null,liveEpoch=0;
const esc=window.uiEsc,n=(v,d=0)=>v==null||!Number.isFinite(+v)?'—':(+v).toLocaleString('zh-CN',{minimumFractionDigits:d,maximumFractionDigits:d});
const money=v=>v==null?'—':n(v/10000,2)+' 万';const pct=v=>v==null?'—':n(v*100,1)+'%';const qty=p=>Object.values(p||{}).reduce((a,b)=>a+b,0);
const local=()=>{const p=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'medium',hour12:false}).format(new Date());return {date:p.slice(0,10),time:p.slice(11,19)}};
const b=(title,value='',note='',scope='')=>`<div class="blk${scope?' '+scope:''}"><div class="k">${title}</div>${value?`<div class="v">${value}</div>`:''}${note?`<div class="s">${note}</div>`:''}</div>`;
const judgment=(value,detail='')=>b('当前判定',[value,detail].filter(Boolean).join('<br>'),'','strategy-judgment');
const rule=(text,hit)=>`<span${hit?' class="rule-hit"':''}>${text}</span>`;
const leg=(name,value,body)=>`<article class="leg"><div class="leg-top"><span>${name}</span><div><b>${value}</b>${value==='待确认'?'':'<small>手</small>'}</div></div>${body}</article>`;
const formula=r=>`A${legAmount(r.a)} · B${legAmount(r.b)} · C${legAmount(r.c)} · D${legAmount(r.d)}${known(r.c)&&r.c<0?' · C为底仓扣除项':''}`;
const grid=[{max:5000,label:'≤ 5,000',lots:10},{max:5250,label:'5,000 &lt; 指数 ≤ 5,250',lots:8},{max:5500,label:'5,250 &lt; 指数 ≤ 5,500',lots:6},{max:6000,label:'5,500 &lt; 指数 ≤ 6,000',lots:4},{max:Infinity,label:'&gt; 6,000',lots:2}];
const aIndex=p=>grid.findIndex(g=>p<=g.max);const aLots=p=>grid[aIndex(p)].lots;
function targetAt(r,spot){
 const p=r.snapshot,base=Math.max(0,Math.min(10,aLots(spot)+r.b+r.c));let d=r.d;if(spot<p.ma250*.99||base===0)d=0;d=Math.min(d,r.d_protection?.active?r.d_protection.max_lots:4,10-base);
 const maxLev=Math.floor(r.equity*2/(p.futures[r.ic_code]?.close*200));return Math.max(0,Math.min(base+d,r.cool?0:10,maxLev));
}
const known=v=>typeof v==='number'&&Number.isFinite(v);
const legAmount=value=>known(value)?String(Math.abs(value)):'待确认';
const missing=what=>'数据缺失：'+what+'；暂不判定';
function rollingPut(r,code){return !!code&&((r.rolling_exits||[]).includes(code)||(r.snapshot?.options?.[code]?.days??Infinity)<=10);}
function canAddPut(r){
 const policy=PACK.policy||{},gate=r.put?.iv_gate,iv=r.snapshot?.atm_iv?.value,active=gate?.enabled===true||r.snapshot?.mo_iv_gate_enabled===true||r.rule_version===policy.version||r.snapshot?.date>=(policy.effective_date||'2026-12-02');
 return !rollingPut(r,r.put?.code)&&(!active||(gate?.enabled===true&&gate?.allowed===true&&known(iv)&&iv>0&&iv<.30&&known(gate.value)&&gate.value>0&&gate.value<.30));
}
function moGate(r){
 const policy=PACK.policy||{},iv=r.snapshot.atm_iv,gate=r.put?.iv_gate,active=r.snapshot.mo_iv_gate_enabled===true||r.rule_version===policy.version||r.snapshot.date>=(policy.effective_date||'2026-12-02');
 if(rollingPut(r,r.put?.code))return `近ATM隐波 ${pct(iv?.value)} · 旧约滚动退出，不得补买`;
 if(!active)return '本信号未启用隐波门槛';
 return `近ATM隐波 ${pct(iv?.value)} · ${canAddPut(r)?'可买入/补仓':'暂停买入/补仓'}`;
}
function ruleVersionForDay(day){
 const chain=[PACK.d_protection_transition,PACK.rolln6_transition].filter(t=>t?.effective_date&&t?.previous_rule).sort((a,b)=>a.effective_date.localeCompare(b.effective_date));
 for(const t of chain)if(day&&day<t.effective_date)return t.previous_rule;
 return PACK.rule_version;
}
function seriesVersion(day){
 const rb=PACK?.rolln6_rebase;return rb&&day>=rb.start&&day<=rb.end?PACK.rule_version:ruleVersionForDay(day);
}
const protectionTarget=r=>r?.rule_version===PACK?.roll20_transition?.previous_rule&&known(PACK?.roll20_transition?.previous_cover)?PACK.roll20_transition.previous_cover:known(PACK?.config?.put_cover)?PACK.config.put_cover:null;
const protectionRule=()=>protectionTarget()==null?'Delta 目标待确认':`固定 Delta ${n(protectionTarget()*100)}%`;
function moThreshold(r){
 if(protectionTarget(r)==null)return '保护目标待确认';
 if(rollingPut(r,r.put?.code))return '旧约滚动退出中，不得补买；退出完成后按新约重算';
 const pk=r.put?.code,p=r.snapshot,held=r.mo_target?.[pk]||0,q=p.options[pk];if(!q||!r.ic_lots)return '暂无可比 Put 或 IC 空仓';
 const den=r.put.signal_nominal*protectionTarget(r)/(p.index1000*100),max=r.put.capped??0;let up=held+1;while(up-held<Math.max(1,Math.floor(up*.1)))up++;
 const min=Math.max(1,Math.floor(held*.1)), inc=den/up,dec=den/(held-min+1);
 const rows=[];if(canAddPut(r)&&up<=60&&inc>=.1&&inc<=1)rows.push(`|Delta| ≤ 约 ${n(inc,4)} 且近ATM隐波 &lt;30% → 开始补保`);if(held>=min&&dec<1)rows.push(`|Delta| &gt; 约 ${n(dec,4)} → 开始减保`);
 const nextGrid=grid.slice(0,aIndex(p.index500)).reverse().find(g=>g.lots!==r.a);let joint='';
 if(canAddPut(r)&&nextGrid){const numIC=targetAt(r,nextGrid.max),unit=p.futures[r.ic_code]?.close;const raw=Math.floor(numIC*unit*200*protectionTarget(r)/(p.index1000*100*Math.max(Math.abs(q.delta),.1)));joint=`<br>若中证500 ≤ ${n(nextGrid.max)}，IC 参考目标 ${numIC} 手 → Put 理论 ${raw} 张（资金/容量约束前）`;}
 return (rows.join('<br>')||(canAddPut(r)?'维持当前数量':'暂停新增；减仓与退出照常'))+joint;
}
function icCard(r,phase){
 const p=r.snapshot,ci=r.cinfo||{},validSpot=known(p.index500),validMA=known(p.ma250)&&p.ma250>0,g=validSpot?aIndex(p.index500):-1;
 const model=qty(r.ic_target),note=r.delta_kind==='implied-intraday'?'盘中预判':'收盘正式';
 const aTable=`<table class="lv"><tbody>${grid.map((x,i)=>`<tr${i===g&&known(r.a)&&r.a===x.lots?' class="on"':''}><td><span>${x.label}</span></td><td><span>${x.lots} 手</span></td></tr>`).join('')}</tbody></table>`;
 const aNow=validSpot&&known(r.a)?`中证500 ${n(p.index500,3)} → ${r.a} 手`:missing('中证500或A手数');
 const inTrend=validSpot&&validMA,lower=validMA?p.ma250*.99:null,below=inTrend&&p.index500<lower;
 const maLabel=`MA250 ${n(p.ma250,2)}`,lowerLabel=`本次下轨 ${n(lower,2)}`;
 const bNow=validMA?`${maLabel} · 上轨 ${n(p.ma250*1.01,2)} · ${lowerLabel}`:missing('MA250');
 const bDetail=validMA&&(!validSpot||!known(r.b))?missing('中证500或B手数'):'';
 const cKnown=known(r.c)&&known(ci.rate)&&ci.date&&ci.code,cInitial=r.c===0&&Object.keys(ci).length===0;
 const cNow=cKnown?`${esc(ci.date)}判定${esc(ci.code)}贴水 ${pct(ci.rate)} → ${legAmount(r.c)} 手`:cInitial?'尚无换月判定，初始状态 → 0 手':missing('换月贴水判定');
 const cDetail=cKnown&&r.c<0?'底仓扣除项':'';
 const dp=r.d_protection,change=PACK.d_protection_transition,showCap=!!change||!!dp;
 const base=known(r.a)&&known(r.b)&&known(r.c)?Math.max(0,Math.min(10,r.a+r.b+r.c)):null,limit=base==null?null:Math.min(dp?.active?dp.max_lots:4,10-base);
 const dNow=validMA?`${maLabel} · ${lowerLabel}`:missing('MA250');
 const coverStatus=dp?`${dp.coverage_date?esc(dp.coverage_date)+' 收盘覆盖 '+pct(dp.coverage):'前一收盘覆盖待确认'} · ${dp.iv_blocked?'隐波门槛暂停新增':'隐波门槛允许新增'} · ${dp.active?`D 临时上限 ${dp.max_lots} 手`:'未触发临时上限'}`:change?'从下一有效信号起判定':'';
 const dDetail=[known(r.d_pnl)?`累计期货净盈利 ${money(r.d_pnl)}`:'',coverStatus,validMA&&(!inTrend||base==null||!known(r.d)||!known(r.d_pnl))?missing('D判定所需数据'):''].filter(Boolean).join('<br>');
 let dThreshold;
 if(!inTrend||base==null||!known(r.d)||!known(r.d_pnl))dThreshold=missing('D触发条件');
 else if(r.cool)dThreshold='回撤冷却中，结束后按当时条件重算';
 else if(base===0)dThreshold='底仓恢复为正后，按盈利条件重算';
 else if(r.d>=limit)dThreshold=`已达本腿上限 ${limit} 手`;
 else if(!known(r.d_need)||r.d_need<0)dThreshold=missing('下一档盈利门槛');
 else {
  const profit=r.d_need===0?'累计期货净盈利已达下一档':`累计期货净盈利 ≥ ${money(r.d_pnl+r.d_need)}元`;
  dThreshold=`下一档 ${r.d+1} 手：下次收盘不低于届时下轨，且${profit}`;
 }
 const bHit=inTrend&&known(r.b),dHit=inTrend&&base!=null&&known(r.d)&&known(r.d_pnl);
 const bRule=bHit?(p.index500>p.ma250*1.01?0:below?1:2):-1,cRule=cKnown?(ci.rate>=.1?0:ci.rate<.03?1:2):-1;
 const cHit=cKnown&&r.c===[2,-2,0][cRule],dReset=dHit&&(base===0||below)&&r.d===0,dGain=dHit&&!below&&base>0&&r.d>0;
 const bRules=[rule('指数 &gt; 上轨（MA250 × 1.01） → 2 手',bRule===0),rule('指数 &lt; 下轨（MA250 × 0.99） → 0 手',bRule===1)].join('<br>');
 const cRules='仅在到期换月时，按新近月年化贴水判定<br>'+[rule('≥10% → 2 手（计入底仓）',cHit&&cRule===0),rule('&lt;3% → 2 手（扣除底仓）',cHit&&cRule===1),rule('其余 → 0 手',cHit&&cRule===2)].join('；');
 const dRules=rule('重置后累计期货净盈利的50%覆盖一手12%估算保证金 → 每档 1 手，最多 4 手（'+dThreshold+'）',dGain&&!dp?.active)+'<br>'+rule('底仓为 0 或指数跌破下轨（MA250 × 0.99） → 0 手',dReset)+(showCap?'<br>'+rule('前一收盘 Put 实际 Delta 覆盖 &lt; 20%，且隐波门槛暂停新增 → D 最多 2 手',dp?.active&&!dReset):'');
 return `<section class="model icmo-model"><header class="model-h"><div class="model-total"><span class="k">IC 目标</span><b>${model}</b><small>手</small></div><div class="model-formula">${formula(r)}${r.model!==model?` · 模型 ${r.model} → 最终 ${model} 手`:''}</div></header><div class="leg-row icmo-legs">
 ${leg('A 网格',legAmount(r.a),b('规则',aTable)+judgment(aNow))}
 ${leg('B 趋势',legAmount(r.b),b('规则','',bRules)+judgment(bNow,bDetail))}
 ${leg('C 换月贴水',legAmount(r.c),b('规则','',cRules)+judgment(`${cNow}<br>${nextC(p)}`,cDetail))}
 ${leg('D 盈利再投',legAmount(r.d),b('规则','',dRules)+judgment(dNow,dDetail))}</div></section>`;
}
function nextC(p){
 const f=Object.keys(p.futures||{}).sort(),near=p.futures?.[f[0]],nxt=f[1];
 if(!near?.expiry||!nxt)return '下次重判待确认（数据缺失：到期日或新近月合约）';
 return `下次${esc(near.expiry)}按新近月${esc(nxt)}的贴水重判`;
}
function basis(p,code){const q=p.futures?.[code];return q&&q.days>0&&q.close>0?(p.index500-q.close)/p.index500*365/q.days:null;}
function freshPut(p){
 const rows=[];for(const [code,q] of Object.entries(p.options||{})){
  if(!code.includes('-P-')||!(q.close>0)||q.volume<500||q.oi<100||q.delta==null||Math.abs(q.delta)<.05||Math.abs(q.delta)>.98||q.days<15||q.days>90||Math.abs(q.strike/p.index1000-.95)>.04)continue;
  rows.push({code,q,score:Math.abs(q.days-45)/45+Math.abs(q.strike/p.index1000-.95)/.025});
 }return rows.sort((a,b)=>a.score-b.score||b.q.volume-a.q.volume||a.code.localeCompare(b.code))[0]||null;
}
function priorIcDecision(r){
 const day=r.state_date,held=r.before_state?.futures;
 if(!day||day>=r.snapshot?.date||!held)return null;
 const matches=positions=>positions&&Object.keys({...held,...positions}).every(code=>(held[code]||0)===(positions[code]||0));
 const signal=(PACK.signal_history||[]).find(s=>s.phase==='close'&&s.snapshot?.date===day&&matches(s.ic_target));
 return signal||(PACK.history_live||[]).find(s=>s.date===day&&matches(s.futures))||null;
}
function icLegReasons(r){
 const prev=priorIcDecision(r),p=r.snapshot,ci=r.cinfo,dp=r.d_protection,oldDp=prev?.d_protection;
 if(!prev)return [];
 const changed=k=>known(prev[k])&&known(r[k])&&prev[k]!==r[k],out=[];
 if(changed('a')&&known(p.index500)){
  const g=aIndex(p.index500),higher=r.a<prev.a;
  if(g>=0&&grid[g].lots===r.a){
   const edge=higher?grid[g-1]?.max:grid[g].max;
   if(known(edge))out.push(`A 网格：中证500 ${n(p.index500,2)} 点，${higher?'高于':'不高于'} ${n(edge)} 点，进入${higher?'减仓':'加仓'}档`);
  }
 }
 if(changed('b')&&known(p.ma250)&&p.ma250>0&&known(p.index500)){
  if(r.b>prev.b&&p.index500>p.ma250*1.01)out.push(`B 趋势：中证500高于上轨 ${n(p.ma250*1.01,2)} 点，增加趋势仓`);
  if(r.b<prev.b&&p.index500<p.ma250*.99)out.push(`B 趋势：中证500低于下轨 ${n(p.ma250*.99,2)} 点，撤掉趋势仓`);
 }
 if(changed('c')&&ci?.date===p.date&&ci.code&&known(ci.rate)){
  const rounded=Number((ci.rate*100).toFixed(2)),boundary=ci.rate<.10&&rounded===10?10:ci.rate<.03&&rounded===3?3:null;
  const rate=boundary?`略低于 ${boundary}%`:`${n(ci.rate*100,2)}%`;
  const detail=ci.rate>=.10?`${rate}，达到 10%，计入底仓`:ci.rate<.03?`${rate}${boundary===3?'':'，低于 3%'}，扣除底仓`:prev.c>0?`${rate}${boundary===10?'':'，未达 10%'}，不再计入底仓`:`${rate}，不低于 3%，不再扣除底仓`;
  out.push(`C 换月贴水：${ci.code} 年化贴水 ${detail}`);
 }
 const capped=d=>d?.active&&d.raw_lots>d.applied_lots;
 if(capped(dp)&&(!capped(oldDp)||dp.applied_lots!==oldDp.applied_lots))out.push(`D 盈利再投：前收保护不足且隐波门槛不允许新增，临时最多 ${dp.max_lots} 手`);
 else if(!capped(dp)&&capped(oldDp)&&r.d>=oldDp.raw_lots)out.push('D 盈利再投：保护限制解除，恢复盈利仓');
 else if(changed('d')&&r.d>prev.d&&!capped(dp))out.push('D 盈利再投：累计期货净盈利达到加仓档');
 else if(changed('d')&&r.d===0){
  if(known(p.index500)&&known(p.ma250)&&p.ma250>0&&p.index500<p.ma250*.99)out.push('D 盈利再投：中证500跌破下轨，撤掉盈利仓');
  else if([r.a,r.b,r.c].every(known)&&r.a+r.b+r.c<=0)out.push('D 盈利再投：底仓归零，撤掉盈利仓');
 }
 return out;
}
function orderReason(t,r){
 if(t.asset!=='future'){
  if(t.tag==='put_roll_transfer')return '旧约部分卖出后覆盖不足，提前接新约';
  if(t.tag==='delta_trim')return '按 IC 敞口和 Put Delta 重算，减少保护';
  if(t.tag==='put_buy')return `补足保护 · 参考权利金 ${money(Math.abs(t.quantity)*(r.snapshot.options[t.code]?.close||t.price)*100)}`;
  if(t.tag==='put_roll_or_flat')return qty(r.ic_target)?'Put 临近到期，滚动换约':'IC 清仓，撤掉保护';
  return reason(t.tag);
 }
 if(t.tag==='emergency_delever')return reason(t.tag);
 const before=r.before_state||PACK.state,old=Object.keys(before.futures||{})[0],next=Object.keys(r.ic_target||{})[0],oldLots=qty(before.futures),newLots=qty(r.ic_target),pieces=[];
 if(old&&next&&old!==next){const ob=basis(r.snapshot,old),nb=basis(r.snapshot,next),days=r.snapshot.futures[old]?.days,forced=days!=null&&days<=3,advantage=ob!=null&&nb!=null&&(nb-ob)>=.03;
  const near=Object.keys(r.snapshot.futures||{}).filter(k=>(r.snapshot.futures[k]?.days??0)>=10).sort()[0],back=!forced&&next===near&&ob!=null&&nb!=null&&((nb-ob)>=.01||Math.max(nb,ob)<.06);
  if(t.quantity<0)return `${forced?'临近到期':advantage?'主动切换':back?'切回近月':'换约'}，平旧约换至 ${next}`;
  pieces.push(forced?'强制换月，开新约':advantage?`年化贴水多 ${n((nb-ob)*100,2)} 个百分点（门槛 3）`:back?(nb-ob>=.01?`近月贴水领先 ${n((nb-ob)*100,2)} 个百分点（门槛 1）`:'近月与持仓贴水都低于 6%'):'换约后开新约');
 }
 if(oldLots!==newLots){
  pieces.push(...icLegReasons(r));
  if(r.model!==newLots)pieces.push((r.risk_reason||[]).join('、')||'资金或敞口约束');
  if(!pieces.length)return '本次信号未记录具体调仓原因';
 }
 return pieces.join('；')||'按 IC 信号调整';
}
function putCosts(r){
 const p=r.snapshot,adds=(r.trades||[]).filter(t=>t.asset==='option'&&t.quantity>0),cuts=(r.trades||[]).filter(t=>t.asset==='option'&&t.quantity<0&&t.tag!=='expiry_cash');
 const buys=adds.reduce((a,t)=>a+t.quantity*(p.options[t.code]?.close??t.price)*100,0),sales=cuts.reduce((a,t)=>a+Math.abs(t.quantity)*(p.options[t.code]?.close??t.price)*100,0);
 const cash=[adds.length?`买 ${qtyByTrades(adds)} 张 · 支出 ${money(buys)}`:'无需买入',cuts.length?`卖 ${qtyByTrades(cuts)} 张 · 回收 ${money(sales)}`:''].filter(Boolean).join('<br>');
 const premium=b('本次权利金',cash);
 if(qty(r.mo_target)===0)return premium;
 let content='';
 for(const [code,count] of Object.entries(r.mo_target||{})){
  const q=p.options[code];if(!(count>0)||!q||q.close==null)continue;
  const value=q.close*100*count,intr=Math.max(q.strike-p.index1000,0)*100*count;
  content+=b(esc(code),`${count} 张 · ${n(q.close,1)} 点 · 市值 ${money(value)}`,`剩余 ${q.days} 天 · ${q.strike>p.index1000?'实值':'虚值'}`);
  content+=b('到期情景','',`到期指数 ≥ ${n(q.strike)}：Put归零<br>到期指数为 ${n(p.index1000,2)}：价值 ${money(intr)}，较当前减少 ${money(value-intr)}`);
 }
 const prior=PACK.roll20_transition?.previous_rule===r.rule_version&&!!PACK.roll20_transition;
 const fresh=!prior&&protectionTarget(r)!=null&&canAddPut(r)?freshPut(p):null;
 if(fresh){const q=fresh.q,nom=(p.futures[r.ic_code]?.close||0)*200*qty(r.ic_target),raw=Math.floor(nom*protectionTarget(r)/(p.index1000*100*Math.max(Math.abs(q.delta),.1)));
  content+=b('空仓新建参考',esc(fresh.code),`${q.days} 天 · 虚值 ${n((1-q.strike/p.index1000)*100,2)}% · ${n(q.close,1)} 点<br>理论 ${raw} 张 · 权利金 ${money(raw*q.close*100)} · 买入需隐波 &lt;30%`);
 }
 return premium+(content?`<details><summary>${canAddPut(r)?'保费与新建参考':'保费与持仓详情'}</summary>${content}</details>`:'');
}
const qtyByTrades=ts=>ts.reduce((a,t)=>a+Math.abs(t.quantity),0);
function moCard(r){
 const pi=r.put||{},p=r.snapshot,sum=qty(r.mo_target),heldState=r.before_state?.options||PACK.state?.options,q=p.options[pi.code],cur=projectExpected(r)?.coverage;
 const validQty=positions=>!!positions&&Object.values(positions).every(v=>known(v)&&v>=0);
 const validState=validQty(r.mo_target)&&validQty(heldState)&&/^\d{4}-\d{2}-\d{2}$/.test(p.date||'');
 const iv=p.atm_iv,gate=pi.iv_gate,rolling=rollingPut(r,pi.code)||Object.keys(heldState||{}).some(code=>heldState[code]>0&&rollingPut(r,code));
 const highIV=gate?.enabled===true&&gate.allowed===false&&!iv?.crosscheck_disagrees&&known(iv?.value)&&iv.value>=.30&&known(gate.value)&&gate.value>=.30;
 const rules=[rule('近ATM隐波 &lt;30% 才新增',gate?.enabled===true&&canAddPut(r)&&!rolling),rule('近ATM隐波 ≥30% 不新增',highIV),rule('旧约剩余≤10天退出且不得补买',rolling)].join('；');
 const caps=`每日买入≤${esc(PACK.config?.day_buy_lots??'—')}张 · 卖出≤${esc(PACK.config?.day_sell_lots??'—')}张 · 分别累计`;
 const prior=r.rule_version===PACK.roll20_transition?.previous_rule&&!!PACK.roll20_transition;
 const next=prior?'待本策略新信号':q?moThreshold(r):'等待合格 Put 与近ATM隐波低于30%';
 const position=validState?`调整前 ${qty(heldState)} → 操作后目标 ${sum} 张`:missing('MO 持仓或目标');
 const transfer=r.roll_transfer, floor=PACK.config?.roll_cover_floor;
 const bridge=known(floor)?`<br>${rule(`旧约部分卖出后覆盖不足 ${pct(floor).replace('.0%','%')}，可提前接新约`,Boolean(transfer?.filled))}`:'';
 const detail=q?`Delta ${n(q.delta,4)} · 操作后覆盖 ${pct(cur)}`:esc(pi.reason||'IC 空仓，不新增 Put');
 return `<section class="model icmo-model"><header class="model-h"><div class="model-total"><span class="k">MO Put 目标</span><b>${sum}</b><small>张</small></div></header><div class="icmo-put-body">${b('规则',`45 天 · 5% 虚值 · ${protectionRule()}`,`${rules}<br>${caps}${bridge}${PACK.policy?.gross_cap_force_reduce===false?`<br>MO名义敞口超过净资产${n(PACK.config?.option_gross_cap)}倍，只暂停新增，不因此减仓`:''}<br>调仓参考：${next}`,'strategy-rules')}${judgment(position,`${moGate(r)}<br>${detail}`)}${putCosts(r)}</div></section>`;
}
function previewIdleReason(r,asset){
 const before=r.before_state,targets=asset==='future'?r.ic_target:r.mo_target,held=asset==='future'?before?.futures:before?.options;
 const attempts=(r.attempts||[]).filter(t=>t.requested>0),blocked=attempts.some(t=>!(t.capacity>0));
 if(asset==='option'&&rollingPut(r,r.put?.code))return 'MO Put 暂无买卖 · 旧约滚动退出中，不得重新补买';
 if(asset==='option'&&attempts.length)return blocked?'MO Put 暂无买卖 · 成交容量不足，暂未成交':'MO Put 暂无买卖 · 买卖受资金或成交约束，暂未成交';
 if(asset==='option'&&!canAddPut(r)){
  const iv=r.snapshot?.atm_iv?.value,why=!known(iv)||iv<=0?'隐波数据缺失':iv>=.30?`近ATM隐波 ${pct(iv)}，未低于30%`:'隐波校验未通过';
  return `MO Put 暂无买卖 · ${why}，暂停买入/补仓；未触发减仓或换约`;
 }
 if(!targets||!held)return `${asset==='future'?'IC':'MO Put'} 暂无买卖 · 持仓或目标数据缺失，暂不判定`;
 const same=Object.keys({...held,...targets}).every(code=>(held[code]||0)===(targets[code]||0));
 if(asset==='future')return same?`IC 暂无买卖 · ${qty(targets)?'数量及合约不变':'维持空仓'}${r.risk_reason?.length?'；'+r.risk_reason.join('、'):''}`:'IC 暂无买卖 · 目标尚未完成，暂未成交';
 return same?`MO Put 暂无买卖 · ${qty(targets)?'未触发数量调整或换约':'暂无符合条件的买入'}`:'MO Put 暂无买卖 · 目标尚未完成，暂未成交';
}
function adviceTime(value){
 if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value)||!Number.isFinite(Date.parse(value)))return '待确认';
 return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'medium',hour12:false}).format(new Date(value));
}
function previewPutRollReason(t,r,trades){
 if(t.tag!=='put_roll_or_flat'||t.quantity>=0||!qty(r.ic_target))return orderReason(t,r);
 const exit='旧约临近到期';
 if(trades.some(x=>x.tag==='put_roll_transfer'))return exit+'，部分卖平后提前接新约';
 if(trades.some(x=>x.quantity>0&&x.code!==t.code))return exit+'，滚动换约';
 if(r.mo_target?.[t.code]>0)return exit+'，尚未全部卖平，未买入新约';
 const {iv_gate:gate,reason:why}=r.put||{},iv=r.snapshot?.atm_iv;
 if(gate?.enabled===true&&gate.allowed===false&&why&&why===gate.reason){
  if(iv?.crosscheck_disagrees)return exit+'；近 ATM 隐波校验未通过，未买入新约';
  if(!known(iv?.value)||!known(gate.value))return exit+'；近 ATM 隐波数据缺失，未买入新约';
  if(known(gate.threshold)&&gate.value>=gate.threshold&&iv.value>=gate.threshold){
   return `${exit}；近 ATM 隐波估算 ${pct(iv.value)}，未低于 ${n(gate.threshold*100)}%，未买入新约`;
  }
 }
 return `${exit}；未买入新约${why?'（'+why+'）':''}`;
}
function adviceRow(r,asset,phase){
 const name=asset==='future'?'IC':'MO Put',trades=(r?.trades||[]).filter(t=>t.asset===asset);
 const rollReason=asset==='option'&&(phase==='preview'||trades.some(x=>x.tag==='put_roll_transfer'));
 if(!r)return {name,suggestion:phase==='preview'?'暂无预判建议':'暂无收盘建议',reason:phase==='preview'?'预判数据未就绪':'收盘数据未就绪'};
 if(trades.length)return {name,suggestion:trades.map(t=>`${t.code} · ${t.tag==='expiry_cash'?'到期结算':t.quantity>0?'买开':'卖平'} ${Math.abs(t.quantity)} ${asset==='future'?'手':'张'}`).join('；'),reason:[...new Set(trades.map(t=>(rollReason?previewPutRollReason(t,r,trades):orderReason(t,r)).split(' · 参考权利金')[0]))].join('；')};
 const idle=previewIdleReason(r,asset),split=idle.indexOf(' · ');
 return {name,suggestion:'暂无买卖',reason:split>=0?idle.slice(split+3):idle};
}
function orderTable(r,phase){
 const title=phase==='preview'?'预判买卖':'收盘买卖';
 const reference=adviceTime(r?.reference_time||r?.snapshot?.asof),suggested=adviceTime(r&&Object.prototype.hasOwnProperty.call(r,'display_published_at')?r.display_published_at:r?.published_at);
 const rows=['future','option'].map(asset=>{
  const row=adviceRow(r,asset,phase);
  return `<p class="signal-advice-row" data-asset="${asset}"><span class="advice-name">${row.name}</span><span> · </span><span class="advice-suggestion">${esc(row.suggestion)}</span><span> · </span><span>${esc(row.reason)}</span></p>`;
 }).join('');
 return `<section class="current-actions signal-advice" data-advice="${phase}"><div class="current-actions-head"><h3><span>${title}</span></h3><p class="signal-advice-times"><span>参考时间 ${esc(reference)}</span><span> · </span><span>建议时间 ${esc(suggested)}</span>${r?.basis==='historical_preview_recalculation'||r?.basis==='historical_close_recalculation'?' <span>· 历史参考</span>':''}</p></div><div class="signal-advice-lines">${rows}</div></section>`;
}
const reasons={current_plan:'本次操作',signal_or_risk:'IC 信号或资金约束',put_roll_or_flat:'到期滚动 / IC 归零',delta_trim:'Delta 减保',put_buy:'补足保护',put_value_cap:'单手保费上限',exposure_cap_reduce:'敞口上限',emergency_delever:'压力现金减仓',expiry_cash:'到期现金结算'};const reason=k=>reasons[k]||k;
// Display estimate only; backend execution/risk parameters remain unchanged.
function displayedMargin(rows){
 if(!Array.isArray(rows)||rows.some(z=>!known(z.qty)||z.qty<0||z.qty>0&&(!known(z.mark)||z.mark<=0)))return null;
 return rows.reduce((total,z)=>total+(z.qty===0?0:z.qty*z.mark*200*.12),0);
}
// Read-only close projection: use the same starting batches and orders as 收盘买卖.
function projectExpected(r){
 const p=r?.snapshot,asof=r?.reference_time||p?.asof;
 if(!p?.date||adviceTime(asof).slice(0,10)!==p.date||!Array.isArray(r.trades))return null;
 const positive=x=>known(x)&&x>0,out={ic:[],mo:[],asof};
 let fn=0,on=0,unknown=false;
 for(const [type,asset,targets] of [['ic','future',r.ic_target],['mo','option',r.mo_target]]){
  if(!targets||typeof targets!=='object'||Array.isArray(targets)||!Object.values(targets).every(n=>Number.isSafeInteger(n)&&n>=0))return null;
  const existing=new Map((r.expected?.[type]||[]).map(z=>[z.code,z]));
  for(const [code,count] of Object.entries(targets)){
   if(count===0)continue;
   const before=existing.get(code),batches=(before?.batches||[]).map(b=>({...b}));
   const held=(asset==='future'?r.before_state?.futures:r.before_state?.options)?.[code]??before?.qty??0;
   const total=()=>batches.reduce((sum,b)=>sum+b.qty,0);
   let traceable=batches.every(b=>Number.isSafeInteger(b.qty)&&b.qty>0)&&total()===held;
   for(const t of r.trades.filter(t=>t.asset===asset&&t.code===code)){
    if(!traceable||!Number.isSafeInteger(t.quantity)){traceable=false;break;}
    if(t.quantity>0)batches.push({asof,qty:t.quantity,price:positive(t.price)?t.price:null,reference:true});
    else{
     let left=-t.quantity;
     while(left>0&&batches.length){const b=batches[0],used=Math.min(b.qty,left);b.qty-=used;left-=used;if(b.qty===0)batches.shift();}
     if(left>0)traceable=false;
    }
   }
   const bs=traceable&&total()===count?batches:[];
   const average=bs.length&&bs.every(b=>positive(b.price))?bs.reduce((sum,b)=>sum+b.qty*b.price,0)/count:null;
   const q=(type==='ic'?p.futures:p.options)?.[code];
   const mark=positive(q?.close)&&q.volume>0?q.close:positive(q?.settle)?q.settle:null;
   const mult=type==='ic'?200:100,z={code,qty:count,batches:bs,average,mark,unrealized:average!=null&&mark!=null?(mark-average)*count*mult:null};
   if(type==='ic'){if(mark!=null)fn+=count*mark*mult;else unknown=true;}
   else{z.value=mark!=null?count*mark*mult:null;if(known(q?.delta)&&positive(p.index1000))on+=count*Math.abs(q.delta)*p.index1000*mult;else unknown=true;}
   out[type].push(z);
  }
 }
 out.coverage=!unknown&&fn>0?on/fn:null;return out;
}
function expected(r){
 const booked=r?.review?.execution==='same_close_model';
 const post=r?.post_close_holdings;
 const e=booked?(post?.state_date===r.snapshot?.date&&post.asof===r.snapshot?.asof?post:null):projectExpected(r);
 const heading=`<div class="sec"><h2>当前持仓</h2><span class="side">${e?`${esc(adviceTime(e.asof).slice(0,16).replace(' ',' · '))} · `:''}按收盘${booked?'模拟':'建议估算'}</span><div class="section-actions"><button onclick="window.icmoOpenHistory()">查看持仓历史</button></div></div>`;
 if(!e)return heading+'<section class="panel"><div class="foot">暂无可用的收盘建议</div></section>';
 const sum=(rows,key)=>rows.some(z=>z[key]==null)?null:rows.reduce((a,z)=>a+z[key],0);
 const k=(title,value)=>`<div class="kpi"><div class="lb"><span>${title}</span></div><div class="vl"><span>${value}</span></div></div>`;
 const pane=(type,rows)=>{
 const count=rows.reduce((a,z)=>a+z.qty,0),codes=rows.map(z=>esc(z.code)).join(' · ')||'空仓';
 const bs=rows.flatMap(x=>x.batches.length?x.batches.map(z=>`<tr><td><span>${esc(x.code)}</span></td><td><span>${esc(z.asof?z.asof.replace('T',' ').slice(0,16):z.date)}</span></td><td><span>${z.qty} ${type==='IC'?'手':'张'}</span></td><td><span>${n(z.price,2)}${z.reference?'（参考）':''}</span></td></tr>`):[`<tr><td><span>${esc(x.code)}</span></td><td colspan="3"><span>批次数据暂缺</span></td></tr>`]);
 const amount=type==='IC'?money(displayedMargin(rows)):`${money(sum(rows,'value'))} <small>（Delta ${pct(e.coverage)}）</small>`;
 return `<section class="model icmo-model simulation-pane"><header class="model-h"><div class="model-total"><span class="k">${type==='IC'?'IC持仓':'MO Put持仓'}</span><b>${count}</b><small>${type==='IC'?'手':'张'}</small></div><div class="model-meta"><span>${codes}</span></div></header><div class="kpis simulation-kpis">${k('持仓均价',rows.length===1?n(rows[0].average,2):rows.length?'分合约':'—')}${k('最新价',rows.length===1?n(rows[0].mark,2):rows.length?'分合约':'—')}${k('持仓损益',money(sum(rows,'unrealized')))}${k(type==='IC'?'保证金（12%）':'期权市值',amount)}</div><div class="simulation-batches"><h4><span>持仓批次</span></h4><div class="tbx"><table class="wrap-cells"><thead><tr><th>合约</th><th>开仓时间</th><th>数量</th><th>开仓价</th></tr></thead><tbody>${bs.join('')||'<tr><td colspan="4"><span>空仓</span></td></tr>'}</tbody></table></div></div></section>`;
 };
 return `${heading}<section class="panel current-signal simulation-position"><div class="icmo-strategies">${pane('IC',e.ic||[])}${pane('MO',e.mo||[])}</div></section>`;
}
// Current-rule archive only. Each history view owns its page and date selection.
let HISTORY=null,HISTORY_KEY='',HISTORY_LOADING=null,HISTORY_ROWS=[],HISTORY_TRADES=[];
let HISTORY_INDEX_BACKFILL=null,HISTORY_INDEX_LOADING=null;
const HISTORY_SIZE=100,HISTORY_VIEW={tab:'trades',daily:0,trades:0,date:''};
const validIndexClose=value=>known(value)&&value>0;
const indexCloseText=value=>validIndexClose(value)?n(value,2):'—';
function historyIndexText(date,recent){
 const value=recent.get(date);
 return indexCloseText(validIndexClose(value)?value:HISTORY_INDEX_BACKFILL?.[date]);
}
function loadHistoryIndex(){
 if(HISTORY_INDEX_LOADING)return;
 HISTORY_INDEX_LOADING=window.readJSON('data/margin_balance.json').then(data=>{
  const closes=data?.index?.['中证500'];
  if(!closes||Array.isArray(closes)||typeof closes!=='object')return;
  HISTORY_INDEX_BACKFILL=closes;
  // Fill only these cells so a response does not reset the date, scroll or focus.
  const nowRecent=new Map((PACK.index_history||[]).map(row=>[row.date,row.close]));
  for(const cell of document.querySelectorAll?.('#historyPanel [data-history-index]')||[]){
   cell.textContent=historyIndexText(cell.dataset.historyIndex,nowRecent);
  }
 }).catch(()=>{});
}
function history(){return versionedHistory();}
function historyPager(tab,count){
 const total=Math.max(1,Math.ceil(count/HISTORY_SIZE)),page=HISTORY_VIEW[tab];
 return `<nav class="section-actions history-pager" aria-label="${tab==='daily'?'逐日净资产与持仓':'变仓记录'}分页"><button id="historyPrev" type="button" onclick="window.icmoHistoryPage('${tab}',${page-1})" ${page===0?'disabled':''}><span>上一页</span></button><label for="historyPageSelect"><span>页码</span><select id="historyPageSelect" aria-label="${tab==='daily'?'逐日':'变仓'}页码" onchange="window.icmoHistoryPage('${tab}',Number(this.value))">${Array.from({length:total},(_,i)=>`<option value="${i}" ${i===page?'selected':''}>第 ${i+1}/${total}页</option>`).join('')}</select></label><button id="historyNext" type="button" onclick="window.icmoHistoryPage('${tab}',${page+1})" ${page+1>=total?'disabled':''}><span>下一页</span></button></nav>`;
}
function mergeHistoryRows(){
 const byDate=new Map((HISTORY?.rows||[]).map(x=>[x.date,x]));
 for(const x of PACK.history_live||[])if(x.phase==='forward_close'&&x.date>HISTORY.metrics?.end&&x.rule_version===seriesVersion(x.date))byDate.set(x.date,x);
 const ascending=[...byDate.values()].sort((a,b)=>a.date.localeCompare(b.date));
 HISTORY_ROWS=ascending.slice().reverse();HISTORY_TRADES=ascending.flatMap(d=>(d.trades||[]).map(t=>({...t,phase:t.phase||d.phase,date:t.date||d.date}))).reverse();
}
function historyMargin(row){
 const {margin,option_value:putValue}=row;
 if(!known(margin)||margin<0||!known(putValue)||putValue<0)return '—';
 return n((margin+putValue)/10000,1)+' 万';
}
function renderHistory(){
 mergeHistoryRows();
 const body=document.getElementById('expectedHistoryBody'),daily=HISTORY_VIEW.tab==='daily';
 const tab=HISTORY_VIEW.tab,rows=daily?HISTORY_ROWS:HISTORY_TRADES,total=Math.max(1,Math.ceil(rows.length/HISTORY_SIZE));
 HISTORY_VIEW[tab]=Math.max(0,Math.min(total-1,HISTORY_VIEW[tab]));
 const page=HISTORY_VIEW[tab],slice=rows.slice(page*HISTORY_SIZE,(page+1)*HISTORY_SIZE),m=HISTORY.metrics||{};
 const holdings=p=>esc(Object.entries(p||{}).map(([code,count])=>code+' × '+count).join('；')||'空仓');
 const head=daily?['日期','中证500指数（点）','净资产','占用保证金','IC','MO Put','近ATM隐波']:['日期','合约','操作数量','参考价','费用（元）'];
 const recent=new Map((PACK.index_history||[]).map(row=>[row.date,row.close]));
 if(daily&&slice.some(row=>!validIndexClose(recent.get(row.date))))loadHistoryIndex();
 const cells=daily?slice.map(x=>`<tr data-date="${esc(x.date)}" ${x.date===HISTORY_VIEW.date?'class="history-selected"':''}><td><span>${esc(x.date)}</span></td><td><span data-history-index="${esc(x.date)}">${historyIndexText(x.date,recent)}</span></td><td><span>${money(x.equity)}</span></td><td><span>${historyMargin(x)}</span></td><td><span>${holdings(x.futures)}</span></td><td><span>${holdings(x.options)}</span></td><td><span>${pct(x.atm_iv?.value)}</span></td></tr>`).join(''):slice.map(t=>`<tr><td><span>${esc(t.date)}</span></td><td><span>${esc(t.code)}</span></td><td><span>${t.quantity>0?'买开':'卖平'} ${Math.abs(t.quantity)}</span></td><td><span>${n(t.price,2)}</span></td><td><span>${n(t.fee,2)}</span></td></tr>`).join('');
 body.innerHTML=`<div class="section-actions history-tabs" role="tablist" aria-label="持仓历史视图"><button id="historyDailyTab" type="button" role="tab" aria-selected="${daily}" aria-controls="historyPanel" tabindex="${daily?0:-1}" onclick="window.icmoHistoryTab('daily')"><span>逐日净资产与持仓</span></button><button id="historyTradesTab" type="button" role="tab" aria-selected="${!daily}" aria-controls="historyPanel" tabindex="${daily?-1:0}" onclick="window.icmoHistoryTab('trades')"><span>变仓记录</span></button></div><p class="history-meta">记录区间 · ${esc(HISTORY_ROWS.at(-1)?.date||'—')}—${esc(HISTORY_ROWS[0]?.date||'—')} · ${HISTORY_ROWS.length}日</p><p class="history-meta">回测（官方同日收盘代理） ${esc(m.start||'—')}—${esc(m.end||'—')} · 期末净资产 ${money(m.terminal_equity)} · 年化 ${pct(m.cagr)} · 最大回撤 ${pct(m.mdd)} · 夏普 ${n(m.sharpe,3)} · 卡玛 ${n(m.calmar,3)}</p><section id="historyPanel" role="tabpanel" aria-labelledby="${daily?'historyDailyTab':'historyTradesTab'}">${daily?`<div class="section-actions history-date"><label for="historyDateSelect"><span>查看日期</span><select id="historyDateSelect" aria-label="查看逐日日期" onchange="window.icmoHistoryDate(this.value)"><option value="">选择日期跳转</option>${HISTORY_ROWS.map(x=>`<option value="${esc(x.date)}" ${x.date===HISTORY_VIEW.date?'selected':''}>${esc(x.date)}</option>`).join('')}</select></label></div>`:''}<p class="history-count" role="status">${daily?'逐日记录':'变仓记录'} ${rows.length}${daily?'日':'笔'} · 第 ${page+1}/${total}页</p>${historyPager(tab,rows.length)}<div class="tbx history-table"><table class="wrap-cells" aria-label="${daily?'逐日净资产与持仓':'变仓记录'}"><thead><tr>${head.map(x=>`<th><span>${x}</span></th>`).join('')}</tr></thead><tbody>${cells||`<tr><td colspan="${head.length}"><span>${daily?'暂无逐日数据':'暂无变仓记录'}</span></td></tr>`}</tbody></table></div></section>`;
}
async function versionedHistory(){
 const body=document.getElementById('expectedHistoryBody'),h=PACK?.history_refresh;
 if(!h?.path||(h.rule_version!==PACK.rule_version&&h.rule_version!==PACK.d_protection_transition?.previous_rule)){body.innerHTML='<p>持仓历史尚未就绪</p>';return;}
 const key=h.path+'?v='+encodeURIComponent(h.generated_at);
 if(HISTORY_KEY!==key){
  body.innerHTML='<p>读取当前规则历史…</p>';
  if(!HISTORY_LOADING||HISTORY_LOADING.key!==key){
   const promise=window.readJSON(key).then(data=>{if(!Array.isArray(data.rows)||data.rule_version!==h.rule_version)throw Error('invalid current-rule history');return data;});
   HISTORY_LOADING={key,promise};
  }
  const loading=HISTORY_LOADING;
  try{
   const data=await loading.promise;if(HISTORY_LOADING!==loading)return;
   HISTORY=data;HISTORY_KEY=key;
   const ascending=[...HISTORY.rows].sort((a,b)=>a.date.localeCompare(b.date));
   HISTORY_ROWS=ascending.slice().reverse();HISTORY_TRADES=ascending.flatMap(d=>(d.trades||[]).map(t=>({...t,phase:d.phase,date:t.date||d.date}))).reverse();
  }catch(e){body.innerHTML='<p>当前规则历史读取失败</p><button type="button" onclick="window.icmoHistory()"><span>重试</span></button>';return;}
  finally{if(HISTORY_LOADING===loading)HISTORY_LOADING=null;}
 }
 renderHistory();
}
window.icmoHistory=versionedHistory;
window.icmoHistoryTab=tab=>{
 if(!['daily','trades'].includes(tab)||!HISTORY)return;
 HISTORY_VIEW.tab=tab;renderHistory();document.getElementById(tab==='daily'?'historyDailyTab':'historyTradesTab')?.focus?.();document.getElementById('expectedHistoryBody').scrollTop=0;
};
window.icmoHistoryPage=(tab,page)=>{
 if(tab!==HISTORY_VIEW.tab||!Number.isInteger(page)||!HISTORY)return;
 HISTORY_VIEW[tab]=page;if(tab==='daily')HISTORY_VIEW.date='';renderHistory();document.getElementById('historyPageSelect')?.focus?.();document.getElementById('expectedHistoryBody').scrollTop=0;
};
window.icmoHistoryDate=date=>{
 const index=HISTORY_ROWS.findIndex(x=>x.date===date);if(index<0)return;
 HISTORY_VIEW.date=date;HISTORY_VIEW.daily=Math.floor(index/HISTORY_SIZE);HISTORY_VIEW.tab='daily';renderHistory();document.getElementById('historyDateSelect')?.focus?.();document.querySelector?.('#historyPanel tr.history-selected')?.scrollIntoView({block:'nearest'});
};
document.addEventListener?.('keydown',event=>{
 if(!['historyDailyTab','historyTradesTab'].includes(event.target.id)||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
 event.preventDefault();window.icmoHistoryTab(event.key==='Home'?'daily':event.key==='End'?'trades':HISTORY_VIEW.tab==='daily'?'trades':'daily');
});
window.icmoOpenHistory=()=>{window.uiPanel.open('expectedHistory');history();};
function render(){
 if(!PACK)return;
 const signature=JSON.stringify([PACK.generation,PACK.close?.published_at,PACK.preview?.published_at,PACK.simulation?.asof]);
 if(host.dataset?.renderedSignature===signature)return;
 if(host.dataset)host.dataset.renderedSignature=signature;
 const valid=r=>{if(!r)return false;const day=r.snapshot?.date,t=PACK.rolln6_transition;
  if(day&&t&&day===t.effective_date&&r.phase==='preview'&&r.rule_version===t.previous_rule)return true;
  return !!day&&r.rule_version===seriesVersion(day)};
 const close=valid(PACK.close)?PACK.close:null,preview=valid(PACK.preview)?PACK.preview:null;
 stamp.textContent=close?`${close.snapshot.date} · ${close.snapshot.asof.slice(11,19)}`:'暂无策略信号';
 let html=`<section class="panel current-signal" data-signal="close">${close?`<div class="icmo-strategies">${icCard(close,'close')}${moCard(close)}</div>`:'<div class="foot">暂无策略信号</div>'}${orderTable(close,'close')}${orderTable(preview,'preview')}</section>`;
 html+=expected(close);host.innerHTML=html;
}
window.reloadIC=async()=>{try{const candidate=await window.readJSON('data/ic_mo_strategy.json?t='+Date.now());if(candidate.schema!=='ic-mo-model-1'||!candidate.state||!candidate.close)throw Error('invalid combination data');PACK=candidate;REC=null;render();}catch(e){if(!PACK)host.innerHTML='<section class="panel"><div class="foot">组合数据未就绪，未显示过期或示例交易指令。</div></section>';else render();}};
setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();
})();
