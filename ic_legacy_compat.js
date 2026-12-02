/* Legacy audit helpers only; not loaded by the production dashboard. */
function validAccountDate(value){if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;const d=new Date(value+'T00:00:00Z');return Number.isFinite(d.valueOf())&&d.toISOString().slice(0,10)===value;}
function validateLocalAccount(h){
 const finite=v=>typeof v==='number'&&Number.isFinite(v)?v:null;
 if(!h||!Array.isArray(h.positions)||h.positions.length!==1)throw new Error('首版仅接受一笔IC持仓');
 const p=h.positions[0];if(!p||!/^IC\d{2}(0[1-9]|1[0-2])$/.test(p.contract)||!Number.isInteger(p.lots)||p.lots<0||p.lots>100||!['多','空'].includes(p.direction)||!(finite(p.entry_price)>0)||!validAccountDate(p.entry_date))throw new Error('请检查合约、方向、手数、开仓价与日期');
 for(const k of ['account_balance','d_realized_net_pnl','d_unrealized_net_pnl'])if(h[k]!=null&&finite(h[k])==null)throw new Error('金额必须为有限数字');
 if(h.account_balance<0)throw new Error('账户余额不能为负');
 for(const k of ['as_of','balance_as_of','d_live_start','d_pnl_as_of'])if(h[k]!=null&&!validAccountDate(h[k]))throw new Error('日期无效');
 if(h.balance_kind!=null&&!['equity','cash_excludes_pnl'].includes(h.balance_kind))throw new Error('余额口径无效');
 if(p.last_price!=null&&!(finite(p.last_price)>0))throw new Error('最新价无效');
 if(p.last_date&&!validAccountDate(p.last_date))throw new Error('价格日期无效');
 const rolls=[];
 if(h.rolls!=null){
  if(!Array.isArray(h.rolls))throw new Error('换月记录无效');
  for(const r of h.rolls){
   if(!r||!/^IC\d{2}(0[1-9]|1[0-2])$/.test(r.from)||!/^IC\d{2}(0[1-9]|1[0-2])$/.test(r.to)||!validAccountDate(r.date)||!(finite(r.close_price)>0)||!(finite(r.open_price)>0)||!Number.isInteger(r.lots)||finite(r.realized_pnl)==null)throw new Error('换月记录无效');
   rolls.push({date:r.date,from:r.from,to:r.to,lots:r.lots,direction:r.direction||'多',close_price:r.close_price,open_price:r.open_price,realized_pnl:r.realized_pnl});
  }
 }
 return {as_of:h.as_of||p.entry_date,balance_as_of:h.balance_as_of||h.as_of||p.entry_date,account_balance:finite(h.account_balance),balance_kind:h.balance_kind||null,d_live_start:h.d_live_start||null,d_pnl_as_of:h.d_pnl_as_of||null,d_realized_net_pnl:finite(h.d_realized_net_pnl),d_unrealized_net_pnl:finite(h.d_unrealized_net_pnl),rolls,positions:[{contract:p.contract,direction:p.direction,lots:p.lots,entry_price:p.entry_price,entry_date:p.entry_date,entry_price_kind:p.entry_price_kind||'',last_price:finite(p.last_price),last_date:p.last_date||'',last_price_kind:p.last_price_kind||''}]};
}

function fourContractComparison(day, includeFar){
 const contracts=day.contracts||[],rates=new Map();
 for(const c of contracts){const valid=typeof c.price==='number'&&c.price>0&&day.index_close>0&&c.days>0;rates.set(c.code,valid?(day.index_close-c.price)/day.index_close*365/c.days:null);}
 const eligible=contracts.filter(c=>(includeFar||c.role!=='far')&&c.days>=10&&rates.get(c.code)!=null);
 const near=contracts.find(c=>c.role==='near'),base=eligible.find(c=>c.code===near?.code)||eligible[0];
 const best=list=>list.length?list.reduce((a,b)=>rates.get(b.code)>rates.get(a.code)?b:a):null;
 const opens=base?eligible.filter(c=>c.code!==base.code&&rates.get(c.code)>=rates.get(base.code)+.03-1e-9):[];
 const pick=(best(opens)||base)?.code||null,heldRate=rates.get(day.contract);
 const switches=heldRate!=null?eligible.filter(c=>c.code!==day.contract&&rates.get(c.code)>=heldRate+.02-1e-9):[];
 const switchPick=best(switches)?.code||null;
 return {pick,switchPick,rows:contracts.map(c=>({code:c.code,basis:rates.get(c.code),nearGap:rates.get(c.code)!=null&&base?rates.get(c.code)-rates.get(base.code):null,
  heldGap:rates.get(c.code)!=null&&heldRate!=null?rates.get(c.code)-heldRate:null,
  status:c.role==='far'&&!includeFar?'旧规则未纳入':rates.get(c.code)==null?'行情缺失':c.days<10?'不足10日，不参与':c.code===switchPick?'达到换仓门槛':c.code===day.contract?'当前合约':c.code===pick?'新开仓参考':'参与比较，未触发'}))};
}
window.fourContractComparison=fourContractComparison;

function replayExpectedHoldings(days){
 const snapshots=new Map();let batches=[],held=null,events=[],cycleStart=null,lastChange=null,lastRoll=null,realized=0,realizedKnown=true;
 let previousDate=null;
 const roundMoney=v=>v==null?null:Math.round(v*100)/100;
 const validPrice=v=>typeof v==='number'&&Number.isFinite(v)&&v>0;
 for(let i=0;i<days.length;i++){
  const day=days[i],date=day.date,total=day.total,code=day.contract;
  if(!validAccountDate(date)||(previousDate&&date<=previousDate))throw new Error('回溯日期无效或重复');
  if(!Number.isInteger(total)||total<0||total>10||(total>0&&!/^IC\d{2}(0[1-9]|1[0-2])$/.test(code||'')))throw new Error('回溯合约或手数无效');
  const prices=new Map();for(const row of day.contracts||[]){if(prices.has(row.code))throw new Error('回溯合约报价重复');prices.set(row.code,row.price);}
  const priceOf=c=>validPrice(prices.get(c))?prices.get(c):null;
  const before=batches.reduce((s,b)=>s+b.lots,0),oldCode=held;
  if(before===0&&total>0){cycleStart=date;events=[];realized=0;realizedKnown=true;lastRoll=null;}
  const sell=oldCode!==code?before:Math.max(0,before-total);
  if(sell){
   const exit=priceOf(oldCode),sold=[];let left=sell,pnl=0,known=exit!=null;
   while(left){const b=batches[0],lots=Math.min(left,b.lots);sold.push({...b,lots});if(b.price==null)known=false;else if(exit!=null)pnl+=lots*(exit-b.price)*200;b.lots-=lots;left-=lots;if(b.lots===0)batches.shift();}
   realizedKnown=realizedKnown&&known;if(known)realized+=pnl;
   events.push({date,kind:code!==oldCode?(total?'换出':'清仓'):'减仓',contract:oldCode,lots:sell,price:exit,pnl:known?roundMoney(pnl):null,sold});lastChange=date;
  }
  const remaining=batches.reduce((s,b)=>s+b.lots,0),buy=total-remaining;
  if(buy>0){
   // The first published row may already carry a position; its cost is unknown,
   // not that day's close. A later flat session or full roll removes that ambiguity.
   const initialUnknown=i===0&&day.action==='hold',price=initialUnknown?null:priceOf(code);
   const kind=before>0&&code!==oldCode?(day.action==='roll'?'换月':'切换合约'):(before>0?'加仓':initialUnknown?'期初持仓（成本未知）':'开仓');
   batches.push({date,lots:buy,price,kind,contract:code});events.push({date,kind,contract:code,lots:buy,price,pnl:null});lastChange=date;
   if(before>0&&code!==oldCode)lastRoll=date;
  }
  held=total>0?code:null;
  const validBatches=batches.every(b=>b.price!=null),mark=total?priceOf(held):null;
  const average=total&&validBatches?batches.reduce((s,b)=>s+b.lots*b.price,0)/total:null;
  const unrealized=total===0?0:validBatches&&mark!=null?roundMoney(batches.reduce((s,b)=>s+b.lots*(mark-b.price)*200,0)):null;
  const margin=total===0?0:mark==null?null:roundMoney(total*mark*200*.12);
  snapshots.set(date,{date,contract:held,lots:total,average,mark,unrealized,margin,cycleStart,lastChange,lastRoll,
   entryDate:batches.length?batches[0].date:null,lastEntryDate:batches.length?batches[batches.length-1].date:null,
   realized:realizedKnown?roundMoney(realized):null,batches:batches.map(b=>({...b})),events:events.map(e=>({...e,sold:e.sold?.map(b=>({...b}))})),
   costKnown:validBatches,missingPrice:total>0&&mark==null});previousDate=date;
 }
 return snapshots;
}
window.replayExpectedHoldings=replayExpectedHoldings;
