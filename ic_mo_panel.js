/* Only the current-signal and estimated-holdings host. Member/ranking modules are untouched. */
(() => {
'use strict';
const host=document.getElementById('icDynamic'), stamp=document.getElementById('icmoStamp');let PACK=null,REC=null,liveEpoch=0;
const esc=window.uiEsc,n=(v,d=0)=>v==null||!Number.isFinite(+v)?'—':(+v).toLocaleString('zh-CN',{minimumFractionDigits:d,maximumFractionDigits:d});
const money=v=>v==null?'—':n(v/10000,2)+' 万';const pct=v=>v==null?'—':n(v*100,1)+'%';const qty=p=>Object.values(p||{}).reduce((a,b)=>a+b,0);
const local=()=>{const p=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'medium',hour12:false}).format(new Date());return {date:p.slice(0,10),time:p.slice(11,19)}};
const b=(title,value='',note='',hit=false)=>`<div class="blk"><div class="k">${title}</div>${value?`<div class="v${hit?' judgment-hit':''}">${value}</div>`:''}${note?`<div class="s">${note}</div>`:''}</div>`;
const rule=(text,hit)=>`<span${hit?' class="rule-hit"':''}>${text}</span>`;
const leg=(name,value,body)=>`<article class="leg"><div class="leg-top"><span>${name}</span><div><b>${value}</b>${value==='待确认'?'':'<small>手</small>'}</div></div>${body}</article>`;
const formula=r=>`A${legAmount(r.a)} · B${legAmount(r.b)} · C${legAmount(r.c)} · D${legAmount(r.d)}${known(r.c)&&r.c<0?' · C为底仓扣除项':''}`;
const grid=[{max:5000,label:'≤ 5,000',lots:10},{max:5250,label:'5,000 &lt; 指数 ≤ 5,250',lots:8},{max:5500,label:'5,250 &lt; 指数 ≤ 5,500',lots:6},{max:6000,label:'5,500 &lt; 指数 ≤ 6,000',lots:4},{max:Infinity,label:'&gt; 6,000',lots:2}];
const aIndex=p=>grid.findIndex(g=>p<=g.max);const aLots=p=>grid[aIndex(p)].lots;
function targetAt(r,spot){
 const p=r.snapshot,base=Math.max(0,Math.min(10,aLots(spot)+r.b+r.c));let d=r.d;if(spot<p.ma250*.99||base===0)d=0;d=Math.min(d,4,10-base);
 const maxLev=Math.floor(r.equity*2/(p.futures[r.ic_code]?.close*200));return Math.max(0,Math.min(base+d,r.cool?0:10,maxLev));
}
const known=v=>typeof v==='number'&&Number.isFinite(v);
const legAmount=value=>known(value)?String(Math.abs(value)):'待确认';
const missing=what=>'数据缺失：'+what+'；暂不判定';
function nextA(r){
 if(!known(r.snapshot?.index500)||!known(r.a))return missing('中证500或A手数');
 const idx=aIndex(r.snapshot.index500),down=grid.slice(0,idx).reverse().find(g=>g.lots!==r.a),j=grid.findIndex((g,k)=>k>idx&&g.lots!==r.a);
 return [down?`指数 ≤ ${n(down.max)} → ${down.lots} 手`:'',j>=0?`指数 > ${n(grid[j-1].max)} → ${grid[j].lots} 手`:''].filter(Boolean).join('<br>')||'已在固定档位，无其他变化条件';
}
function nextB(r){
 const p=r.snapshot,h=(PACK.index_history||[]).filter(x=>x.date<=p.date),same=h.at(-1)?.date===p.date;const last= h.slice(-250);const base=last.reduce((s,x)=>s+x.close,0)-(same?last[0]?.close:0);const upper=same?1.01*base/(250-1.01):p.ma250*1.01;const lower=same?.99*base/(250-.99):p.ma250*.99;
 return {upper,lower};
}
function canAddPut(r){
 const policy=PACK.policy||{},gate=r.put?.iv_gate,iv=r.snapshot?.atm_iv?.value,active=gate?.enabled===true||r.snapshot?.mo_iv_gate_enabled===true||r.rule_version===policy.version||r.snapshot?.date>=(policy.effective_date||'2026-12-02');
 return !active||(gate?.enabled===true&&gate?.allowed===true&&known(iv)&&iv>0&&iv<.30&&known(gate.value)&&gate.value>0&&gate.value<.30);
}
function moGate(r){
 const policy=PACK.policy||{},iv=r.snapshot.atm_iv,gate=r.put?.iv_gate,active=r.snapshot.mo_iv_gate_enabled===true||r.rule_version===policy.version||r.snapshot.date>=(policy.effective_date||'2026-12-02');
 if(!active)return '本信号未启用隐波门槛';
 return `近ATM隐波 ${pct(iv?.value)} · ${canAddPut(r)?'可买入/补仓':'暂停买入/补仓'}`;
}
function moThreshold(r){
 const pk=r.put?.code,p=r.snapshot,held=r.mo_target?.[pk]||0,q=p.options[pk];if(!q||!r.ic_lots)return '暂无可比 Put 或 IC 空仓';
 const den=r.put.signal_nominal*.75/(p.index1000*100),max=r.put.capped??0;let up=held+1;while(up-held<Math.max(1,Math.floor(up*.1)))up++;
 const min=Math.max(1,Math.floor(held*.1)), inc=den/up,dec=den/(held-min+1);
 const rows=[];if(canAddPut(r)&&up<=60&&inc>=.1&&inc<=1)rows.push(`|Delta| ≤ 约 ${n(inc,4)} 且近ATM隐波 &lt;30% → 开始补保`);if(held>=min&&dec<1)rows.push(`|Delta| &gt; 约 ${n(dec,4)} → 开始减保`);
 const nextGrid=grid.slice(0,aIndex(p.index500)).reverse().find(g=>g.lots!==r.a);let joint='';
 if(canAddPut(r)&&nextGrid){const numIC=targetAt(r,nextGrid.max),unit=p.futures[r.ic_code]?.close;const raw=Math.floor(numIC*unit*200*.75/(p.index1000*100*Math.max(Math.abs(q.delta),.1)));joint=`<br>若中证500 ≤ ${n(nextGrid.max)}，IC 参考目标 ${numIC} 手 → Put 理论 ${raw} 张（资金/容量约束前）`;}
 return (rows.join('<br>')||(canAddPut(r)?'维持当前数量':'暂停新增；减仓与退出照常'))+joint;
}
function icCard(r,phase){
 const p=r.snapshot,ci=r.cinfo||{},validSpot=known(p.index500),validMA=known(p.ma250)&&p.ma250>0,g=validSpot?aIndex(p.index500):-1;
 const tb=validSpot&&validMA?nextB(r):null,model=qty(r.ic_target),note=r.delta_kind==='implied-intraday'?'盘中预判':'收盘正式';
 const aTable=`<table class="lv"><tbody>${grid.map((x,i)=>`<tr${i===g&&known(r.a)&&r.a===x.lots?' class="on"':''}><td><span>${x.label}</span></td><td><span>${x.lots} 手</span></td></tr>`).join('')}</tbody></table>`;
 const aNow=validSpot&&known(r.a)?`中证500 ${n(p.index500,3)} → ${r.a} 手`:missing('中证500或A手数');
 const inTrend=validSpot&&validMA,below=inTrend&&p.index500<p.ma250*.99;
 const bNow=inTrend&&known(r.b)?`${p.index500>p.ma250*1.01?'高于上轨':below?'低于下轨':'两轨之间，沿用'} → ${r.b} 手`:missing('中证500、MA250或B手数');
 const bDetail=validMA?`MA250 ${n(p.ma250,2)}<br>上轨 ${n(p.ma250*1.01,2)} · 下轨 ${n(p.ma250*.99,2)}`:'';
 const bNext=tb&&known(r.b)?`下次收盘指数 ${r.b?'<':'>'} ${n(r.b?tb.lower:tb.upper,2)} → ${r.b?0:2} 手`:missing('趋势触发价或B手数');
 const cKnown=known(r.c)&&known(ci.rate)&&ci.date&&ci.code,cInitial=r.c===0&&Object.keys(ci).length===0;
 const cNow=cKnown?`判定贴水 ${pct(ci.rate)} → ${legAmount(r.c)} 手`:cInitial?'尚无换月判定，初始状态 → 0 手':missing('换月贴水判定');
 const cDetail=cKnown?`${r.c<0?'底仓扣除项 · ':''}判定日期 ${esc(ci.date)} · ${esc(ci.code)}`:'';
 const base=known(r.a)&&known(r.b)&&known(r.c)?Math.max(0,Math.min(10,r.a+r.b+r.c)):null,limit=base==null?null:Math.min(4,10-base);
 let dReason=!inTrend?'':base===0?'底仓为0':below?'低于下轨':r.d>0?'盈利达标':'盈利未达下一档';
 const dNow=inTrend&&base!=null&&known(r.d)&&known(r.d_pnl)?`${dReason} → ${r.d} 手`:missing('D判定所需数据');
 const dDetail=known(r.d_pnl)?`累计期货净盈利 ${money(r.d_pnl)} · 不含 Put`:'';
 let dNext;
 if(!inTrend||base==null||!known(r.d)||!known(r.d_pnl))dNext=missing('D触发条件');
 else if(r.cool)dNext='回撤冷却中；结束后按当时条件重算';
 else if(base===0)dNext='底仓恢复为正后，按盈利条件重算';
 else if(limit!=null&&r.d>=limit)dNext=`已达本腿上限 ${limit} 手；底仓为0或指数跌破下轨 → 0 手`;
 else if(!known(r.d_need))dNext=missing('下一档盈利门槛');
 else dNext=[below?`指数 ≥ ${n(tb.lower,2)} 且累计净盈利再增 ${money(r.d_need)} → ${r.d+1} 手`:`累计净盈利再增 ${money(r.d_need)} → ${r.d+1} 手`,!below&&r.d>0?'底仓为0或指数跌破下轨 → 0 手':''].filter(Boolean).join('<br>');
 const aHit=validSpot&&known(r.a)&&r.a===grid[g].lots,bHit=inTrend&&known(r.b),dHit=inTrend&&base!=null&&known(r.d)&&known(r.d_pnl);
 const bRule=bHit?(p.index500>p.ma250*1.01?0:below?1:2):-1,cRule=cKnown?(ci.rate>=.1?0:ci.rate<.03?1:2):-1;
 const cHit=cKnown&&r.c===[2,-2,0][cRule],dReset=dHit&&(base===0||below)&&r.d===0,dGain=dHit&&!below&&base>0&&r.d>0;
 const bRules=[rule('指数 &gt; 上轨 → 2 手',bRule===0),rule('指数 &lt; 下轨 → 0 手',bRule===1),rule('两轨之间（含边界）沿用',bRule===2),'上轨 / 下轨 = MA250 × 1.01 / 0.99'].join('<br>');
 const cRules='到期换月时，按新近月年化贴水判定<br>'+[rule('≥10% → 2 手（计入底仓）',cHit&&cRule===0),rule('&lt;3% → 2 手（扣除底仓）',cHit&&cRule===1),rule('其余 → 0 手',cHit&&cRule===2)].join('；')+'<br>保持至下次到期换月';
 const dRules=rule('重置后累计期货净盈利的50%覆盖一手12%估算保证金 → 每档 1 手，最多4手',dGain)+'<br>'+rule('底仓为0或指数跌破下轨 → 0 手',dReset);
 return `<section class="model icmo-model"><header class="model-h"><div class="model-total"><span class="k">IC 目标</span><b>${model}</b><small>手</small></div><div class="model-formula">${formula(r)}${r.model!==model?` · 模型 ${r.model} → 最终 ${model} 手`:''}</div></header><div class="leg-row icmo-legs">
 ${leg('A 网格',legAmount(r.a),b('规则',aTable)+b('当前判定',aNow,'',aHit)+b('变化条件','',nextA(r)))}
 ${leg('B 趋势',legAmount(r.b),b('规则','',bRules)+b('当前判定',bNow,bDetail,bHit)+b('变化条件','',bNext))}
 ${leg('C 换月贴水',legAmount(r.c),b('规则','',cRules)+b('当前判定',cNow,cDetail,cHit)+b('变化条件','',nextC(p)))}
 ${leg('D 盈利再投',legAmount(r.d),b('规则','',dRules)+b('当前判定',dNow,dDetail,dHit)+b('变化条件','',dNext))}</div></section>`;
}
function nextC(p){
 const f=Object.keys(p.futures||{}).sort(),near=p.futures?.[f[0]],nxt=f[1];
 if(!near?.expiry||!nxt)return missing('到期日或新近月合约');
 return `${esc(near.expiry)} 到期换月 → 按新近月贴水重判<br>新近月 ${esc(nxt)}`;
}
function basis(p,code){const q=p.futures?.[code];return q&&q.days>0&&q.close>0?(p.index500-q.close)/p.index500*365/q.days:null;}
function freshPut(p){
 const rows=[];for(const [code,q] of Object.entries(p.options||{})){
  if(!code.includes('-P-')||!(q.close>0)||q.volume<500||q.oi<100||q.delta==null||Math.abs(q.delta)<.05||Math.abs(q.delta)>.98||q.days<15||q.days>90||Math.abs(q.strike/p.index1000-.95)>.04)continue;
  rows.push({code,q,score:Math.abs(q.days-45)/45+Math.abs(q.strike/p.index1000-.95)/.025});
 }return rows.sort((a,b)=>a.score-b.score||b.q.volume-a.q.volume||a.code.localeCompare(b.code))[0]||null;
}
function orderReason(t,r){
 if(t.asset!=='future'){
  if(t.tag==='delta_trim')return '按 IC 敞口和 Put Delta 重算，减少保护';
  if(t.tag==='put_buy')return `补足保护 · 参考权利金 ${money(Math.abs(t.quantity)*(r.snapshot.options[t.code]?.close||t.price)*100)}`;
  if(t.tag==='put_roll_or_flat')return qty(r.ic_target)?'Put 临近到期，滚动换约':'IC 清仓，撤掉保护';
  return reason(t.tag);
 }
 if(t.tag==='emergency_delever')return reason(t.tag);
 const before=r.before_state||PACK.state,old=Object.keys(before.futures||{})[0],next=Object.keys(r.ic_target||{})[0],oldLots=qty(before.futures),newLots=qty(r.ic_target),pieces=[];
 if(old&&next&&old!==next){const ob=basis(r.snapshot,old),nb=basis(r.snapshot,next),days=r.snapshot.futures[old]?.days,forced=days!=null&&days<=3,advantage=ob!=null&&nb!=null&&(nb-ob)>=.03;
  if(t.quantity<0)return `${forced?'临近到期':advantage?'主动切换':'换约'}，平旧约换至 ${next}`;
  pieces.push(forced?'强制换月，开新约':advantage?`年化贴水多 ${n((nb-ob)*100,2)} 个百分点（门槛 3）`:'换约后开新约');
 }
 if(oldLots!==newLots){
  const prevSpot=(PACK.index_history||[]).filter(z=>z.date<r.snapshot.date).at(-1)?.close,prevA=prevSpot==null?null:aLots(prevSpot);
  if(prevA!=null&&prevA!==r.a)pieces.push(`A 网格 ${prevA} → ${r.a} 手`);
  if(r.model!==newLots)pieces.push((r.risk_reason||[]).join('、')||'资金或敞口约束');
  if(!pieces.length)pieces.push(`ABCD 目标 ${r.model} 手`);
 }
 return pieces.join('；')||'按 IC 信号调整';
}
function putCosts(r){
 const p=r.snapshot,adds=(r.trades||[]).filter(t=>t.asset==='option'&&t.quantity>0),cuts=(r.trades||[]).filter(t=>t.asset==='option'&&t.quantity<0&&t.tag!=='expiry_cash');
 const buys=adds.reduce((a,t)=>a+t.quantity*(p.options[t.code]?.close??t.price)*100,0),sales=cuts.reduce((a,t)=>a+Math.abs(t.quantity)*(p.options[t.code]?.close??t.price)*100,0);
 const cash=[adds.length?`买 ${qtyByTrades(adds)} 张 · 支出 ${money(buys)}`:'无需买入',cuts.length?`卖 ${qtyByTrades(cuts)} 张 · 回收 ${money(sales)}`:''].filter(Boolean).join('<br>');
 let content='';
 for(const [code,count] of Object.entries(r.mo_target||{})){
  const q=p.options[code];if(!q||q.close==null)continue;
  const value=q.close*100*count,intr=Math.max(q.strike-p.index1000,0)*100*count;
  content+=b(esc(code),`${count} 张 · ${n(q.close,1)} 点 · 市值 ${money(value)}`,`剩余 ${q.days} 天 · ${q.strike>p.index1000?'实值':'虚值'}`);
  content+=b('到期情景','',`到期指数 ≥ ${n(q.strike)}：Put归零<br>到期指数为 ${n(p.index1000,2)}：价值 ${money(intr)}，较当前减少 ${money(value-intr)}`);
 }
 const fresh=canAddPut(r)?freshPut(p):null;
 if(fresh){const q=fresh.q,nom=(p.futures[r.ic_code]?.close||0)*200*qty(r.ic_target),raw=Math.floor(nom*.75/(p.index1000*100*Math.max(Math.abs(q.delta),.1)));
  content+=b('空仓新建参考',esc(fresh.code),`${q.days} 天 · 虚值 ${n((1-q.strike/p.index1000)*100,2)}% · ${n(q.close,1)} 点<br>理论 ${raw} 张 · 权利金 ${money(raw*q.close*100)} · 买入需隐波 &lt;30%`);
 }
 return b('本次权利金',cash)+`<details><summary>${canAddPut(r)?'保费与新建参考':'保费与持仓详情'}</summary>${content}</details>`;
}
const qtyByTrades=ts=>ts.reduce((a,t)=>a+Math.abs(t.quantity),0);
function moCard(r){const pi=r.put||{},p=r.snapshot,targets=Object.entries(r.mo_target||{}),sum=qty(r.mo_target),held=qty(r.before_state?.options||PACK.state.options),code=pi.code,q=p.options[code],cur=projectExpected(r)?.coverage;
 return `<section class="model icmo-model"><header class="model-h"><div class="model-total"><span class="k">MO Put 目标</span><b>${sum}</b><small>张</small></div></header><div class="icmo-put-body">${b('规则','45 天 · 5% 虚值 · Delta 75%','隐波 &lt;30% 才新增；旧约剩余≤10天换约。')}${b('买入门槛','',moGate(r))}${b('现状',`调整前 ${held} → 操作后目标 ${sum} 张`,q?`Delta ${n(q.delta,4)}${r.delta_kind==='official'?'':'（估算）'} · 目标覆盖 ${pct(cur)}`:esc(pi.reason||'IC 空仓，不新增 Put'))}${putCosts(r)}${b('下次变化','',q?moThreshold(r):'等待合格 Put 与近ATM隐波低于30%；缺数不补造')}</div></section>`;
}
function previewIdleReason(r,asset){
 const before=r.before_state,targets=asset==='future'?r.ic_target:r.mo_target,held=asset==='future'?before?.futures:before?.options;
 const attempts=(r.attempts||[]).filter(t=>t.requested>0),blocked=attempts.some(t=>!(t.capacity>0));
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
function previewActions(r){
 const trades=r.trades||[],idle=['future','option'].filter(asset=>!trades.some(t=>t.asset===asset)).map(asset=>`<p><span>${esc(previewIdleReason(r,asset))}</span></p>`).join('');
 const rows=trades.map(t=>`<tr><td><span>${esc(t.code)}</span></td><td><span><b>${t.tag==='expiry_cash'?'到期结算':t.quantity>0?'买入':'卖出'} ${Math.abs(t.quantity)} ${t.asset==='future'?'手':'张'}</b></span></td><td><span>${esc(orderReason(t,r).split(' · 参考权利金')[0])}</span></td></tr>`).join('');
 return `<section class="current-actions preview-actions"><div class="current-actions-head"><h3><span>预判买卖</span></h3></div>${rows?`<div class="tbx preview-order-table"><table class="wrap-cells"><thead><tr><th>合约</th><th>操作 / 数量</th><th>原因</th></tr></thead><tbody>${rows}</tbody></table></div>`:''}${idle?`<div class="preview-idle">${!rows?'<b><span>暂无买卖</span></b>':''}${idle}</div>`:''}</section>`;
}
function previewHoldings(r){
 const holding=(title,targets,unit,legs='')=>{
  const valid=targets&&Object.values(targets).every(known),count=valid?qty(targets):null;
  const codes=valid?Object.entries(targets).filter(([,v])=>v>0).map(([code,v])=>`${esc(code)} · ${v} ${unit}`).join('<br>')||'空仓':'持仓数据缺失';
  return b(title,`<span>${count==null?'待确认':n(count)+' '+unit}</span>`,[legs,codes].filter(Boolean).map(text=>`<span>${text}</span>`).join('<br>'));
 };
 return `<section class="preview-holdings"><div class="current-actions-head"><h3><span>预判持仓</span></h3><p><span>本次预判操作后的持仓</span></p></div><div class="icmo-preview-targets">${holding('IC',r.ic_target,'手',formula(r))}${holding('MO Put',r.mo_target,'张')}</div></section>`;
}
function orderTable(r,phase){
 if(phase==='preview')return previewActions(r);
 const trades=r.trades||[],before=r.before_state||PACK.state;let positions={future:{...(before.futures||{})},option:{...(before.options||{})}};
 const head=phase==='preview'?'预判买卖':'收盘买卖';
 return `<div class="current-actions"><div class="current-actions-head"><h3>${head}</h3></div>${trades.length?`<div class="tbx icmo-table"><table class="wrap-cells"><thead><tr><th>合约</th><th>操作 / 数量</th><th>调整前 → 目标</th><th>模拟参考价</th><th>原因</th></tr></thead><tbody>${trades.map(t=>{const prior=positions[t.asset][t.code]||0;positions[t.asset][t.code]=prior+t.quantity;return `<tr><td>${esc(t.code)}</td><td><b>${t.tag==='expiry_cash'?'到期结算':t.quantity>0?'买开':'卖平'} ${Math.abs(t.quantity)} ${t.asset==='future'?'手':'张'}</b></td><td>${prior} → ${prior+t.quantity}</td><td>${n(t.price,2)}</td><td>${esc(orderReason(t,r))}</td></tr>`}).join('')}</tbody></table></div>`:'<div class="foot">本次目标无可执行变动</div>'}</div>`;
}
const reasons={current_plan:'本次建议操作（按快照价估算）',signal_or_risk:'IC 信号或资金约束',put_roll_or_flat:'到期滚动 / IC 归零',delta_trim:'Delta 减保',put_buy:'补足保护',put_value_cap:'单手保费上限',exposure_cap_reduce:'敞口上限',emergency_delever:'压力现金减仓',expiry_cash:'到期现金结算'};const reason=k=>reasons[k]||k;
// Display estimate only; backend execution/risk parameters remain unchanged.
function displayedMargin(rows){
 if(!Array.isArray(rows)||rows.some(z=>!known(z.qty)||z.qty<0||z.qty>0&&(!known(z.mark)||z.mark<=0)))return null;
 return rows.reduce((total,z)=>total+(z.qty===0?0:z.qty*z.mark*200*.12),0);
}
function projectExpected(r){
 if(r.executed_holdings)return r.executed_holdings;
 const e=JSON.parse(JSON.stringify(r.expected||{ic:[],mo:[]})),p=r.snapshot,all={};
 for(const z of [...e.ic,...e.mo])all[z.code]=JSON.parse(JSON.stringify(z.batches||[]));
 for(const t of r.trades||[]){let rows=all[t.code]||(all[t.code]=[]);if(t.quantity>0){const q=(t.asset==='future'?p.futures:p.options)[t.code],price=q?.close??t.price;rows.push({date:r.valid_for||p.date,qty:t.quantity,price,source:'current_plan'});}else{let left=-t.quantity;while(left>0&&rows.length){const z=rows[0],n0=Math.min(z.qty,left);z.qty-=n0;left-=n0;if(!z.qty)rows.shift();}if(left)all[t.code]=[];}}
 const out={ic:[],mo:[],state_date:p.date,asof:p.asof,projected:true};let fn=0,on=0;let unknown=false;
 for(const [type,targets] of [['ic',r.ic_target||{}],['mo',r.mo_target||{}]])for(const [code,qty0] of Object.entries(targets)){
  if(!qty0)continue;const bs=all[code]||[],q=(type==='ic'?p.futures:p.options)[code],known=bs.reduce((a,z)=>a+z.qty,0)===qty0&&bs.every(z=>Number.isFinite(z.price));
  const avg=known?bs.reduce((a,z)=>a+z.qty*z.price,0)/qty0:null,mark=q?.close??null,mult=type==='ic'?200:100,z={code,qty:qty0,batches:bs,average:avg,mark,cost_known:known,unrealized:avg!=null&&mark!=null?(mark-avg)*qty0*mult:null,days:q?.days,expiry:q?.expiry,last_change:bs.at(-1)?.date,delta:q?.delta};
  if(type==='ic'){z.margin=displayedMargin([{qty:qty0,mark}]);if(mark!=null)fn+=qty0*mark*200;else unknown=true;}
  else{z.value=mark!=null?qty0*mark*100:null;if(q?.delta!=null)on+=qty0*Math.abs(q.delta)*p.index1000*100;else unknown=true;}
  out[type].push(z);
 }
 out.coverage=!unknown&&fn>0?on/fn:null;return out;
}
function expected(r){
 const sim=PACK.simulation,e=sim?.holdings;if(!e)return '<section class="panel"><div class="foot">暂无模拟仓位</div></section>';
 const sum=(rows,key)=>rows.some(z=>z[key]==null)?null:rows.reduce((a,z)=>a+z[key],0);
 const k=(title,value)=>`<div class="kpi"><div class="lb"><span>${title}</span></div><div class="vl"><span>${value}</span></div></div>`;
 const execution=(sim.events||[]).filter(x=>['preview','open_correction'].includes(x.phase)).at(-1);
 const asof=execution?.asof||sim.origin_asof||e.asof||sim.state.date;
 const date=String(asof).slice(0,10),time=String(asof).includes('T')?String(asof).slice(11,16):'';
 const label=execution?.phase==='open_correction'?'开盘校准':execution?.phase==='preview'?'模拟':time==='15:00'?'收盘模拟':'模拟';
 const pane=(type,rows)=>{
 const count=rows.reduce((a,z)=>a+z.qty,0),codes=rows.map(z=>esc(z.code)).join(' · ')||'空仓';
 const bs=rows.flatMap(x=>(x.batches||[]).map(z=>`<tr><td><span>${esc(x.code)}</span></td><td><span>${esc(z.asof?z.asof.replace('T',' ').slice(0,16):z.date)}</span></td><td><span>${z.qty} ${type==='IC'?'手':'张'}</span></td><td><span>${n(z.price,2)}</span></td></tr>`));
 const amount=type==='IC'?money(displayedMargin(rows)):`${money(sum(rows,'value'))} <small>（Delta ${pct(e.coverage)}）</small>`;
 return `<section class="model icmo-model simulation-pane"><header class="model-h"><div class="model-total"><span class="k">${type==='IC'?'IC持仓':'MO Put持仓'}</span><b>${count}</b><small>${type==='IC'?'手':'张'}</small></div><div class="model-meta"><span>${codes}</span></div></header><div class="kpis simulation-kpis">${k('持仓均价',rows.length===1?n(rows[0].average,2):rows.length?'分合约':'—')}${k('最新价',rows.length===1?n(rows[0].mark,2):rows.length?'分合约':'—')}${k('持仓损益',money(sum(rows,'unrealized')))}${k(type==='IC'?'保证金（12%）':'期权市值',amount)}</div><div class="simulation-batches"><h4><span>持仓批次</span></h4><div class="tbx"><table class="wrap-cells"><thead><tr><th>合约</th><th>开仓时间</th><th>数量</th><th>开仓价</th></tr></thead><tbody>${bs.join('')||'<tr><td colspan="4"><span>空仓</span></td></tr>'}</tbody></table></div></div></section>`;
 };
 return `<div class="sec"><h2>模拟执行仓位</h2><span class="side">${esc(date)}${time?' · '+esc(time):''} · ${label}</span><div class="section-actions"><button onclick="window.icmoOpenHistory()">查看变仓记录</button></div></div><section class="panel current-signal simulation-position"><div class="icmo-strategies">${pane('IC',e.ic||[])}${pane('MO',e.mo||[])}</div></section>`;
}
function phaseName(p){return ({backtest_close:'历史收盘代理',history_rebase:'新规则历史承接',preview:'盘中模拟执行',open_correction:'次日开盘校准',close_mark:'收盘估值/结算',close:'收盘参考',legacy:'旧研究记录',expiry:'到期现金结算'})[p]||p;}
function history(){
 if(PACK.history_refresh){versionedHistory();return;}
 const events=[...(PACK.simulation_legacy_history||PACK.history||[]).map(x=>({...x,phase:'legacy'})),...(PACK.simulation?.events||[])];
 const trades=events.flatMap(d=>(d.trades||[]).map(t=>({...t,phase:t.phase||d.phase,asof:t.asof||d.asof||t.date}))).reverse();
 document.getElementById('expectedHistoryBody').innerHTML=`<p>IC与MO模拟变仓记录。14:45执行与开盘校准分别标记；收盘参考订单不当作执行成交。旧研究记录保留原日期和成本。</p><div class="tbx"><table class="wrap-cells"><thead><tr><th>时间</th><th>执行阶段</th><th>品种 / 合约</th><th>操作数量</th><th>模拟价</th><th>费用</th></tr></thead><tbody>${trades.map(t=>`<tr><td>${esc(t.asof.replace('T',' ').slice(0,19))}</td><td>${esc(phaseName(t.phase))}</td><td>${t.asset==='future'?'IC':'MO'}<br>${esc(t.code)}</td><td>${t.quantity>0?'买开':'卖平'} ${Math.abs(t.quantity)}</td><td>${n(t.price,2)}</td><td>${n(t.fee)}</td></tr>`).join('')||'<tr><td colspan="6">暂无模拟变仓</td></tr>'}</tbody></table></div>`;
}
let HISTORY=null,HISTORY_KEY='';
async function versionedHistory(version='new',page=0,dayPage=0){
 const h=PACK.history_refresh,key=version==='new'?h.path:h.old_path;
 const body=document.getElementById('expectedHistoryBody');
 if(!HISTORY||HISTORY_KEY!==key){
  body.innerHTML='<p>读取已归档的新规则历史…</p>';
  try{HISTORY=await window.readJSON(key+'?v='+encodeURIComponent(h.generated_at));HISTORY_KEY=key;}catch(e){body.innerHTML='<p>历史读取失败，未用旧结果替代新规则</p>';return;}
 }
 const rows=[...HISTORY.rows].sort((a,b)=>a.date.localeCompare(b.date));const all=rows.flatMap(d=>(d.trades||[]).map(t=>({...t,phase:d.phase,asof:d.date,iv:d.atm_iv?.value}))).reverse();const size=100,total=Math.max(1,Math.ceil(all.length/size));page=Math.max(0,Math.min(total-1,page));const dayTotal=Math.ceil(rows.length/100);dayPage=Math.max(0,Math.min(dayTotal-1,dayPage));const m=HISTORY.metrics;
 body.innerHTML=`<div class="section-actions"><button onclick="window.icmoHistory('new',0)">${version==='new'?'当前 · ':''}新规则IV30</button><button onclick="window.icmoHistory('old',0)">${version==='old'?'当前 · ':''}旧规则无门槛</button></div><p>${esc(HISTORY.rule_version)} · ${h.start}—${h.end} · ${rows.length}日<br>官方同日收盘代理回测，非真实14:45成交；旧规则及旧发布包完整归档，当前模拟仓位已衔接新版历史末态，旧状态完整归档</p><p>期末净资产 ${money(m.terminal_equity)} · 年化 ${pct(m.cagr)} · 最大回撤 ${pct(m.mdd)} · 夏普 ${n(m.sharpe,3)} · 卡玛 ${n(m.calmar,3)}</p><details><summary>查看逐日净资产与持仓</summary><div class="tbx"><table class="wrap-cells"><thead><tr><th>日期</th><th>净资产</th><th>IC</th><th>MO Put</th><th>近ATM隐波</th></tr></thead><tbody>${rows.slice().reverse().slice(dayPage*100,(dayPage+1)*100).map(x=>`<tr><td>${esc(x.date)}</td><td>${money(x.equity)}</td><td>${esc(Object.entries(x.futures).map(([k,n])=>k+' × '+n).join('；')||'空仓')}</td><td>${esc(Object.entries(x.options).map(([k,n])=>k+' × '+n).join('；')||'空仓')}</td><td>${pct(x.atm_iv?.value)}</td></tr>`).join('')}</tbody></table></div><p>逐日历史第 ${dayPage+1}/${dayTotal}页</p><div class="section-actions"><button onclick="window.icmoHistory('${version}',${page},${dayPage-1})" ${dayPage===0?'disabled':''}>较新日期</button><button onclick="window.icmoHistory('${version}',${page},${dayPage+1})" ${dayPage+1===dayTotal?'disabled':''}>较早日期</button></div></details><p>变仓记录 ${all.length}笔 · 第 ${page+1}/${total}页</p><div class="tbx"><table class="wrap-cells"><thead><tr><th>日期</th><th>口径</th><th>合约</th><th>操作数量</th><th>参考价</th><th>费用</th></tr></thead><tbody>${all.slice(page*size,(page+1)*size).map(t=>`<tr><td>${esc(t.date)}</td><td>${t.phase==='backtest_close'?'收盘代理回测':'前向模拟'}</td><td>${esc(t.code)}</td><td>${t.quantity>0?'买开':'卖平'} ${Math.abs(t.quantity)}</td><td>${n(t.price,2)}</td><td>${n(t.fee)}</td></tr>`).join('')}</tbody></table></div><div class="section-actions"><button onclick="window.icmoHistory('${version}',${page-1})" ${page===0?'disabled':''}>上一页</button><button onclick="window.icmoHistory('${version}',${page+1})" ${page+1===total?'disabled':''}>下一页</button></div>`;
}
window.icmoHistory=versionedHistory;
window.icmoOpenHistory=()=>{window.uiPanel.open('expectedHistory');history();};
function render(){
 if(!PACK)return;
 const signature=JSON.stringify([PACK.generation,PACK.close?.published_at,PACK.preview?.published_at,PACK.simulation?.asof]);
 if(host.dataset?.renderedSignature===signature)return;
 if(host.dataset)host.dataset.renderedSignature=signature;
 const close=PACK.close,preview=PACK.preview?.rule_version===PACK.rule_version?PACK.preview:null;
 stamp.textContent=close?`${close.snapshot.date} · ${close.snapshot.asof.slice(11,19)}`:'暂无收盘信号';
 let html=close?`<section class="panel current-signal" data-signal="close"><div class="icmo-strategies">${icCard(close,'close')}${moCard(close)}</div>${orderTable(close,'close')}</section>`:'<section class="panel"><div class="foot">暂无收盘信号</div></section>';
 html+=`<div class="sec"><h2>14:45预判信号</h2><span class="side">${preview?esc(preview.snapshot.date+' · 参考 '+preview.snapshot.asof.slice(11,19)+' · 生成 '+(preview.published_at||'').slice(11,19)):'14:35起采集 · 暂无预判'}</span></div>`;
 if(preview)html+=`<section class="panel current-signal" data-signal="preview">${orderTable(preview,'preview')}${previewHoldings(preview)}</section>`;
 html+=expected(preview||close);host.innerHTML=html;
}
window.reloadIC=async()=>{try{const candidate=await window.readJSON('data/ic_mo_strategy.json?t='+Date.now());if(candidate.schema!=='ic-mo-model-1'||!candidate.state||!candidate.close)throw Error('invalid combination data');PACK=candidate;REC=null;render();}catch(e){if(!PACK)host.innerHTML='<section class="panel"><div class="foot">组合数据未就绪，未显示过期或示例交易指令。</div></section>';else render();}};
setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();
})();
