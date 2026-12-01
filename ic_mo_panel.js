/* Only the current-signal and estimated-holdings host. Member/ranking modules are untouched. */
(() => {
'use strict';
const host=document.getElementById('icDynamic'), stamp=document.getElementById('icmoStamp');let PACK=null,REC=null,liveEpoch=0;
const esc=window.uiEsc,n=(v,d=0)=>v==null||!Number.isFinite(+v)?'—':(+v).toLocaleString('zh-CN',{minimumFractionDigits:d,maximumFractionDigits:d});
const money=v=>v==null?'—':n(v/10000,2)+' 万';const pct=v=>v==null?'—':n(v*100,1)+'%';const qty=p=>Object.values(p||{}).reduce((a,b)=>a+b,0);
const local=()=>{const p=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'medium',hour12:false}).format(new Date());return {date:p.slice(0,10),time:p.slice(11,19)}};
const b=(title,value='',note='')=>`<div class="blk"><div class="k">${title}</div>${value?`<div class="v">${value}</div>`:''}${note?`<div class="s">${note}</div>`:''}</div>`;
const leg=(name,value,body)=>`<article class="leg"><div class="leg-top"><span>${name}</span><div><b>${value}</b><small>手</small></div></div>${body}</article>`;
const formula=r=>`A${r.a} + B${r.b}${r.c<0?' − C'+Math.abs(r.c):' + C'+r.c} + D${r.d}`;
const grid=[{max:5000,label:'≤ 5,000',lots:10},{max:5250,label:'5,000 &lt; 指数 ≤ 5,250',lots:8},{max:5500,label:'5,250 &lt; 指数 ≤ 5,500',lots:6},{max:6000,label:'5,500 &lt; 指数 ≤ 6,000',lots:4},{max:Infinity,label:'&gt; 6,000',lots:2}];
const aIndex=p=>grid.findIndex(g=>p<=g.max);const aLots=p=>grid[aIndex(p)].lots;
function targetAt(r,spot){
 const p=r.snapshot,base=Math.max(0,Math.min(10,aLots(spot)+r.b+r.c));let d=r.d;if(spot<p.ma250*.99||base===0)d=0;d=Math.min(d,4,10-base);
 const maxLev=Math.floor(r.equity*2/(p.futures[r.ic_code]?.close*200));return Math.max(0,Math.min(base+d,r.cool?0:10,maxLev));
}
function nextA(r){const idx=aIndex(r.snapshot.index500);const down=grid.slice(0,idx).reverse().find(g=>g.lots!==r.a);const j=grid.findIndex((g,k)=>k>idx&&g.lots!==r.a);return [down?`≤ ${n(down.max)} → A${down.lots} / IC ${targetAt(r,down.max)} 手`:'',j>=0?`&gt; ${n(grid[j-1].max)} → A${grid[j].lots} / IC ${targetAt(r,grid[j-1].max+.0001)} 手`:''].filter(Boolean).join('<br>')||'无新的价格档位变化';}
function nextB(r){
 const p=r.snapshot,h=(PACK.index_history||[]).filter(x=>x.date<=p.date),same=h.at(-1)?.date===p.date;const last= h.slice(-250);const base=last.reduce((s,x)=>s+x.close,0)-(same?last[0]?.close:0);const upper=same?1.01*base/(250-1.01):p.ma250*1.01;const lower=same?.99*base/(250-.99):p.ma250*.99;
 return {upper,lower};
}
function moGate(r){
 const policy=PACK.policy||{},iv=r.snapshot.atm_iv,gate=r.put?.iv_gate,active=r.snapshot.mo_iv_gate_enabled===true||r.rule_version===policy.version||r.snapshot.date>=(policy.effective_date||'2026-12-02');
 if(!active)return `本信号按变更前规则计算；隐波门槛自 ${esc(policy.effective_date||'2026-12-02')} 生效，不倒改历史目标`;
 const value=iv?.value;return `近ATM隐波 ${pct(value)} · ${iv?.kind==='settle'?'官方结算反解估算':'盘中双边中间价反解估算'}<br>${gate?.allowed?'低于30%，允许按差额买入/补仓':esc(gate?.reason||'隐波不可验证，暂停新增Put')}；减仓和退出照常`;
}
function moThreshold(r){
 const pk=r.put?.code,p=r.snapshot,held=r.mo_target?.[pk]||0,q=p.options[pk];if(!q||!r.ic_lots)return '暂无可比 Put 或 IC 空仓';
 const den=r.put.signal_nominal*.75/(p.index1000*100),max=r.put.capped??0;let up=held+1;while(up-held<Math.max(1,Math.floor(up*.1)))up++;
 const min=Math.max(1,Math.floor(held*.1)), inc=den/up,dec=den/(held-min+1);
 const rows=[];if(up<=60&&inc>=.1&&inc<=1)rows.push(`|Delta| ≤ 约 ${n(inc,4)} 且近ATM隐波 &lt;30% → 开始补保`);if(held>=min&&dec<1)rows.push(`|Delta| &gt; 约 ${n(dec,4)} → 开始减保`);
 const nextGrid=grid.slice(0,aIndex(p.index500)).reverse().find(g=>g.lots!==r.a);let joint='';
 if(nextGrid){const numIC=targetAt(r,nextGrid.max),unit=p.futures[r.ic_code]?.close;const raw=Math.floor(numIC*unit*200*.75/(p.index1000*100*Math.max(Math.abs(q.delta),.1)));joint=`<br>若中证500 ≤ ${n(nextGrid.max)}，IC 参考目标 ${numIC} 手 → Put 理论 ${raw} 张（资金/容量约束前）`;}
 return (rows.join('<br>')||'数量受预算或阈值限制')+joint+'<br>新增还须近ATM隐波低于30%；≥30%或缺数不买，减仓与到期退出不受门槛限制<br>仅当合约、IC 名义额与资金限制不变；跨线后以重算数量为准';
}
function icCard(r,phase){
 const p=r.snapshot,g=aIndex(p.index500),ci=r.cinfo||{},tb=nextB(r),next=nextC(p);const model=qty(r.ic_target);const aTable=`<table class="lv"><tbody>${grid.map((x,i)=>`<tr${i===g?' class="on"':''}><td>${x.label}</td><td>${x.lots} 手</td></tr>`).join('')}</tbody></table>`;
 const note=r.delta_kind==='implied-intraday'?'盘中预判':'收盘正式';
 return `<section class="model icmo-model"><header class="model-h"><div class="model-total"><span class="k">IC 目标</span><b>${model}</b><small>手</small></div><div class="model-formula">${formula(r)}${r.model!==model?` · 模型 ${r.model} → 最终 ${model} 手`:''}</div><div class="model-meta">${esc(r.ic_code)} · ${note}</div></header><div class="leg-row icmo-legs">
 ${leg('A 网格',r.a,b('规则',aTable)+b('现状',n(p.index500,3))+b('下次变化','',nextA(r)))}
 ${leg('B 趋势',r.b,b('规则','','站上 MA250 × 1.01 → 2 手<br>跌破 MA250 × 0.99 → 0 手<br>两线之间（含边界）沿用')+b('现状',p.index500>p.ma250*1.01?'站上上轨 → 2 手':p.index500<p.ma250*.99?'低于下轨 → 0 手':'区间内，沿用原状态',`MA250 ${n(p.ma250,2)}<br>上轨 ${n(p.ma250*1.01,2)} · 下轨 ${n(p.ma250*.99,2)}`)+b('下次变化','',r.b?`下次收盘低于 ${n(tb.lower,2)} → B0`:`下次收盘高于 ${n(tb.upper,2)} → B2`))}
 ${leg('C 换月贴水',r.c<0?'减 '+Math.abs(r.c):r.c,b('规则','','到期换月判新近月年化贴水<br>≥10% 加2；&lt;3% 减2；其余0<br>判完保持至下次换月')+b('现状',pct(ci.rate),`${esc(ci.date||'未有判定')} · ${esc(ci.code||'—')} · ${r.c>0?'达到10%，加2手':r.c<0?'低于3%，减2手':'不加不减'}`)+b('下次变化','',next))}
 ${leg('D 盈利再投',r.d,b('规则','','重置后期货盈利的50%够一手12%估算保证金就加1手，最多4手<br>底仓为0或跌破下轨即清零')+b('现状',p.index500<p.ma250*.99?'低于下轨，D 清零':r.d?'盈利支持加仓':'盈利不足加仓',`期货累计盈利 ${money(r.d_pnl)} · 不含 Put`)+b('下次变化','',r.cool?'回撤冷却中':p.index500<p.ma250*.99?`先满足指数 ≥ ${n(tb.lower,2)}，再看盈利门槛`:r.d_need==null?'已达上限':`再赚 ${money(r.d_need)} → D 加 1 手`))}</div></section>`;
}
function nextC(p){
 const f=Object.keys(p.futures).sort();const near=p.futures[f[0]],nxt=f[1];return `${near?.expiry||'日期待确认'} 到期换月 · 新近月 ${esc(nxt||'—')}<br>换月前不按盘中贴水改变 C`;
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
 const p=r.snapshot,targets=Object.entries(r.mo_target||{}),old=r.before_state?.options||PACK.state.options||{},adds=(r.trades||[]).filter(t=>t.asset==='option'&&t.quantity>0),cuts=(r.trades||[]).filter(t=>t.asset==='option'&&t.quantity<0&&t.tag!=='expiry_cash');
 const buys=adds.reduce((a,t)=>a+t.quantity*(p.options[t.code]?.close??t.price)*100,0),sales=cuts.reduce((a,t)=>a+Math.abs(t.quantity)*(p.options[t.code]?.close??t.price)*100,0);
 let html=b('本次买卖现金',adds.length?`新买 ${adds.reduce((a,t)=>a+t.quantity,0)} 张 · 付 ${money(buys)}`:`本次无需买入 · 新增支出 0`,cuts.length?`计划卖平 ${cuts.reduce((a,t)=>a+Math.abs(t.quantity),0)} 张，回收约 ${money(sales)}，不是重新支付全仓权利金`:'新建、加仓才支付对应新增权利金；费用另计');
 const cashBlock=html;html='';
 for(const [code,count] of targets){const q=p.options[code];if(!q||q.close==null)continue;const paid=q.close*100*count,intr=Math.max(q.strike-p.index1000,0)*100*count,time=paid-intr;
  html+=b('持有旧约 ≠ 今天新建',`${esc(code)} · 当前参考市值 ${money(paid)}`,`${count} 张 × ${n(q.close,1)} 点 × 100 元；${old[code]?'模拟账本已有该约，只按差额调整':'新建时需支付权利金'}<br>剩余 ${q.days} 天 · ${q.strike>p.index1000?'目前为实值，不是现在的 5% 虚值新约':'目前为虚值'}`);
  html+=b('到期损失情景','',`若到期交割结算指数 ≥ ${n(q.strike)}，届时该 Put 价值归零；从当前价格计全仓可损失 ${money(paid)}<br>若交割结算指数恰为当前 ${n(p.index1000,3)}，按静态到期计算损失约 ${money(time)}；到期价值约 ${money(intr)}。实际滚动、波动和成交会改变路径。`);
 }
 const fresh=freshPut(p);if(fresh){const code=r.ic_code,fq=p.futures[code],nom=(fq?.close||0)*200*qty(r.ic_target),q=fresh.q,raw=Math.floor(nom*.75/(p.index1000*100*Math.max(Math.abs(q.delta),.1))),cash=raw*q.close*100;
  html+=b('如果现在没有 Put：新建参考',esc(fresh.code),`剩余 ${q.days} 天 · 虚值 ${n((1-q.strike/p.index1000)*100,2)}% · ${n(q.close,1)} 点（每张 ${money(q.close*100)}）<br>按当前 IC 目标，理论 ${raw} 张需约 ${money(cash)}，未经过你实际资金与仓位检查；另须近ATM隐波低于30%，否则不新建；不是当前账本的加仓指令。`);
 }
 return cashBlock+`<details><summary>查看保费、到期损失与空仓新建参考</summary>${html}<div class="hold-note">75% 是当时的名义 Delta 覆盖，不是保证补偿 IC 损失的 75%；IC 跟踪中证500，MO 跟踪中证1000，存在基差风险。贴水不是当月确定现金收益，不能保证覆盖滚动保险费。</div></details>`;
}
function moCard(r){const pi=r.put||{},p=r.snapshot,targets=Object.entries(r.mo_target||{}),sum=qty(r.mo_target),held=qty(r.before_state?.options||PACK.state.options),code=pi.code,q=p.options[code],cur=projectExpected(r)?.coverage;
 return `<section class="model icmo-model"><header class="model-h"><div class="model-total"><span class="k">MO Put 目标</span><b>${sum}</b><small>张</small></div><div class="model-meta">${targets.map(([k,n])=>esc(k)+' × '+n).join('<br>')||'空仓'}</div></header><div class="icmo-put-body">${b('规则','45 天 · 5% 虚值 · Delta 目标 75%','持续持有 IC 时按规则配置保护；仅近ATM隐波低于30%才买入/补仓。≥30%或缺数不新增，不强卖旧仓；到期退出照常，滚入新约也须过门槛。')}${b('买入门槛','',moGate(r))}${b('现状',`调整前 ${held} → 操作后目标 ${sum} 张`,q?`Delta ${n(q.delta,4)} · ${r.delta_kind==='official'?'官方收盘':'盘中隐波反解估算'}<br>操作后估算覆盖 ${pct(cur)}（75% 为理论目标，张数取整及预算可能使实际覆盖不足）`:esc(pi.reason||'IC 空仓，不新增 Put'))}${putCosts(r)}${b('下次变化','',q?moThreshold(r):'等待合格 Put 与近ATM隐波低于30%；缺数不补造')}</div></section>`;
}
function orderTable(r,phase){
 const trades=r.trades||[],before=r.before_state||PACK.state;let positions={future:{...(before.futures||{})},option:{...(before.options||{})}};
 return `<div class="current-actions"><div class="current-actions-head"><h3>${phase==='preview'?'14:45预判信号':'收盘模拟买卖参考'}</h3><p>${esc(r.snapshot.date)} · 行情 ${esc(r.snapshot.asof.slice(11,19))} · ${phase==='preview'?'按保存的14:45附近快照模拟执行；不是当前实时下单指令':'按当天收盘价计算参考目标；只复核，不重复执行'} · IC与MO使用同一快照时点</p></div>${trades.length?`<div class="tbx icmo-table"><table class="wrap-cells"><thead><tr><th>合约</th><th>操作 / 数量</th><th>调整前 → 目标</th><th>模拟参考价</th><th>原因</th></tr></thead><tbody>${trades.map(t=>{const prior=positions[t.asset][t.code]||0;positions[t.asset][t.code]=prior+t.quantity;return `<tr><td>${esc(t.code)}</td><td><b>${t.tag==='expiry_cash'?'到期结算':t.quantity>0?'买开':'卖平'} ${Math.abs(t.quantity)} ${t.asset==='future'?'手':'张'}</b></td><td>${prior} → ${prior+t.quantity}</td><td>${n(t.price,2)}</td><td>${esc(orderReason(t,r))}</td></tr>`}).join('')}</tbody></table></div>`:'<div class="foot">本次目标无可执行变动</div>'}<div class="hold-note">${r.delta_kind==='implied-intraday'?'Delta按当时权利金反解估算，非官方实时Delta；收盘用官方Delta复核。':'收盘信号保留独立目标和参考买卖，不写入14:45主执行仓位。'} 模拟价不等于实际成交。</div></div>`;
}
const reasons={current_plan:'本次建议操作（按快照价估算）',signal_or_risk:'IC 信号或资金约束',put_roll_or_flat:'到期滚动 / IC 归零',delta_trim:'Delta 减保',put_buy:'补足保护',put_value_cap:'单手保费上限',exposure_cap_reduce:'敞口上限',emergency_delever:'压力现金减仓',expiry_cash:'到期现金结算'};const reason=k=>reasons[k]||k;
function projectExpected(r){
 if(r.executed_holdings)return r.executed_holdings;
 const e=JSON.parse(JSON.stringify(r.expected||{ic:[],mo:[]})),p=r.snapshot,all={};
 for(const z of [...e.ic,...e.mo])all[z.code]=JSON.parse(JSON.stringify(z.batches||[]));
 for(const t of r.trades||[]){let rows=all[t.code]||(all[t.code]=[]);if(t.quantity>0){const q=(t.asset==='future'?p.futures:p.options)[t.code],price=q?.close??t.price;rows.push({date:r.valid_for||p.date,qty:t.quantity,price,source:'current_plan'});}else{let left=-t.quantity;while(left>0&&rows.length){const z=rows[0],n0=Math.min(z.qty,left);z.qty-=n0;left-=n0;if(!z.qty)rows.shift();}if(left)all[t.code]=[];}}
 const out={ic:[],mo:[],state_date:p.date,asof:p.asof,projected:true};let fn=0,on=0;let unknown=false;
 for(const [type,targets] of [['ic',r.ic_target||{}],['mo',r.mo_target||{}]])for(const [code,qty0] of Object.entries(targets)){
  if(!qty0)continue;const bs=all[code]||[],q=(type==='ic'?p.futures:p.options)[code],known=bs.reduce((a,z)=>a+z.qty,0)===qty0&&bs.every(z=>Number.isFinite(z.price));
  const avg=known?bs.reduce((a,z)=>a+z.qty*z.price,0)/qty0:null,mark=q?.close??null,mult=type==='ic'?200:100,z={code,qty:qty0,batches:bs,average:avg,mark,cost_known:known,unrealized:avg!=null&&mark!=null?(mark-avg)*qty0*mult:null,days:q?.days,expiry:q?.expiry,last_change:bs.at(-1)?.date,delta:q?.delta};
  if(type==='ic'){z.margin=mark!=null?qty0*mark*200*.15:null;if(mark!=null)fn+=qty0*mark*200;else unknown=true;}
  else{z.value=mark!=null?qty0*mark*100:null;if(q?.delta!=null)on+=qty0*Math.abs(q.delta)*p.index1000*100;else unknown=true;}
  out[type].push(z);
 }
 out.coverage=!unknown&&fn>0?on/fn:null;return out;
}
function expected(r){
 const sim=PACK.simulation,e=sim?.holdings;if(!e)return '<section class="panel"><div class="foot">模拟执行仓位尚未初始化</div></section>';
 const sum=(rows,key)=>rows.some(z=>z[key]==null)?null:rows.reduce((a,z)=>a+z[key],0);
 const k=(title,value,note)=>`<div class="kpi"><div class="lb"><span>${title}</span></div><div class="vl"><span>${value}</span></div><div class="ft"><span>${note}</span></div></div>`;
 const pane=(type,rows)=>{
 const bs=rows.flatMap(x=>(x.batches||[]).map(z=>`<tr><td><span>${esc(x.code)}</span></td><td><span>${esc(z.asof?z.asof.replace('T',' ').slice(0,19):z.date)}${z.phase?'<br>'+esc(phaseName(z.phase)):''}</span></td><td><span>${z.qty} ${type==='IC'?'手':'张'}</span></td><td><span>${n(z.price,2)}</span></td></tr>`));
 const contracts=rows.map(z=>`${esc(z.code)}<small>${z.qty} ${type==='IC'?'手':'张'}</small>`).join('<br>')||'空仓';
 return `<section class="panel estimate-card"><div class="panel-head"><h3><span>${type==='IC'?'IC期货':'MO Put保护'}</span></h3></div><div class="kpis estimate-kpis">${k('模拟执行合约 / 数量',contracts,'模拟承接与执行，未连接券商账户')}${k(type==='IC'?'剩余批次均价':'剩余权利金均价',rows.length===1?n(rows[0].average,2):rows.length?'分合约见批次':'—','FIFO剩余批次加权')}${k('最新估值参考',rows.length===1?n(rows[0].mark,2):rows.length?'分合约':'—',esc(e.asof?.replace('T',' ').slice(0,19)||''))}${k('持仓损益估算',money(sum(rows,'unrealized')),'不等于当日账户盈亏')}${k(type==='IC'?'保证金（15%估算）':'期权市值',money(sum(rows,type==='IC'?'margin':'value')),type==='IC'?'逐合约研究假设':'买入Put，无卖方保证金')}${k(type==='IC'?'最近模拟执行':'Delta覆盖',type==='IC'?esc(sim.events?.filter(x=>x.trades?.some(t=>t.asset==='future')).at(-1)?.asof?.replace('T',' ').slice(0,19)||sim.origin_asof):pct(e.coverage),'14:45执行；有偏差才次日开盘校准')}</div><div class="simulation-batches"><h4><span>${type}剩余持仓批次</span></h4><div class="tbx"><table class="wrap-cells"><thead><tr><th>合约</th><th>模拟成本时间</th><th>数量</th><th>模拟开仓价</th></tr></thead><tbody>${bs.join('')||'<tr><td colspan="4"><span>空仓或旧批次成本未知</span></td></tr>'}</tbody></table></div></div></section>`;
 };
 return `<div class="sec"><h2>模拟执行仓位</h2><span class="side">14:45主执行 · 收盘复核 · 净资产 ${money(sim.state.equity)}</span><div class="section-actions"><button onclick="window.uiPanel.open('expectedHistory')">查看变仓记录</button></div></div><div class="estimate-grid">${pane('IC',e.ic||[])}${pane('MO',e.mo||[])}</div><div class="hold-note">${sim.pending?`收盘目标与模拟执行仓位有偏差，等待${esc(sim.pending.signal_date)}之后首个交易日开盘校准；只执行差额。`:'收盘复核无待执行差额。'} 旧模拟状态完整归档；当前已继承新版历史末态，后续按有效尾盘信号延续。</div>`;
}
function phaseName(p){return ({backtest_close:'历史收盘代理',history_rebase:'新规则历史承接',preview:'14:45模拟执行',open_correction:'次日开盘校准',close_mark:'收盘估值/结算',close:'收盘参考',legacy:'旧研究记录',expiry:'到期现金结算'})[p]||p;}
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
function render(){
 if(!PACK)return;
 const signature=JSON.stringify([PACK.generation,PACK.close?.published_at,PACK.preview?.published_at,PACK.simulation?.asof]);
 if(host.dataset?.renderedSignature===signature)return;
 if(host.dataset)host.dataset.renderedSignature=signature;
 const close=PACK.close,preview=PACK.preview?.rule_version===PACK.rule_version?PACK.preview:null;
 const notice=PACK.history_refresh?b('历史已回刷',`新规则IV30 · ${PACK.history_refresh.start}—${PACK.history_refresh.end} · ${PACK.history_refresh.days}日`,'查看变仓记录默认展示新版历史；旧规则、旧结果完整归档。历史为收盘代理回测，前向模拟已衔接新版历史末态。'):PACK.policy?b('规则更新',`MO新增买入门槛 · 自 ${esc(PACK.policy.effective_date)} 生效`,`近ATM隐波低于30%才买入/补仓；等于或高于30%、缺数不新增。IC与其他规则不变，旧快照不倒改。最近官方结算隐波估算 ${pct(PACK.policy.reference?.value)}`):'';
 stamp.textContent=close?`${close.snapshot.date} ${close.snapshot.asof.slice(11,19)} · 收盘信号`:'暂无收盘信号';
 let html=close?`${notice}<section class="panel current-signal" data-signal="close"><div class="icmo-strategies">${icCard(close,'close')}${moCard(close)}</div>${orderTable(close,'close')}</section>`:'<section class="panel"><div class="foot">暂无收盘信号</div></section>';
 html+=`<div class="sec"><h2>14:45预判信号</h2><span class="side">${preview?esc(preview.snapshot.date+' '+preview.snapshot.asof.slice(11,19))+' · 保留最新有效快照':'暂无已保存预判，不用收盘信号替代'}</span></div>`;
 if(preview)html+=`<section class="panel current-signal" data-signal="preview">${b('买入门槛','',moGate(preview))}<div class="icmo-preview-targets">${b('IC目标',esc(Object.entries(preview.ic_target||{}).map(([k,v])=>k+' × '+v+'手').join('；')||'空仓'),formula(preview))}${b('MO Put目标',esc(Object.entries(preview.mo_target||{}).map(([k,v])=>k+' × '+v+'张').join('；')||'空仓'),'按保存的预判快照计算')}</div>${orderTable(preview,'preview')}</section>`;
 html+=expected(preview||close);host.innerHTML=html;history();
}
window.reloadIC=async()=>{try{const candidate=await window.readJSON('data/ic_mo_strategy.json?t='+Date.now());if(candidate.schema!=='ic-mo-model-1'||!candidate.state||!candidate.close)throw Error('invalid combination data');PACK=candidate;REC=null;render();}catch(e){if(!PACK)host.innerHTML='<section class="panel"><div class="foot">组合数据未就绪，未显示过期或示例交易指令。</div></section>';else render();}};
setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();
})();
