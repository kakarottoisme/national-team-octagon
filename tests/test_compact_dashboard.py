"""UI-only regression for compact investment dashboard; no collectors or account writes."""
from pathlib import Path
from html.parser import HTMLParser
import subprocess, unittest
ROOT=Path(__file__).resolve().parents[1]
PAGES=['index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html','preview.html','margin-preview.html','dashboard.html']
class Scripts(HTMLParser):
 def __init__(self):super().__init__();self.scripts=[];self.current=None
 def handle_starttag(self,t,a):
  if t=='script' and 'src' not in dict(a):self.current=[]
 def handle_data(self,s):
  if self.current is not None:self.current.append(s)
 def handle_endtag(self,t):
  if t=='script' and self.current is not None:self.scripts.append(''.join(self.current));self.current=None
class CompactDashboard(unittest.TestCase):
 def test_current_holdings_cells_use_content_height_and_keep_details(self):
  html=(ROOT/'futures-preview.html').read_text()
  self.assertIn('.simulation-kpis{grid-template-columns:repeat(2,minmax(0,1fr));grid-auto-rows:auto',html)
  self.assertIn('.simulation-kpis .kpi{min-height:0;padding:8px 16px}',html)
  self.assertIn('white-space:normal;overflow-wrap:anywhere;text-overflow:clip',html)
  self.assertIn('.simulation-batches h4{margin-bottom:4px}',html)
  self.assertIn("'futures-preview.html':'futures-holdings-density-20261204'",(ROOT/'dashboard.html').read_text())
 def test_all_inline_scripts_parse_and_panel_is_synced(self):
  for name in PAGES:
   parser=Scripts();parser.feed((ROOT/name).read_text())
   for script in parser.scripts:
    r=subprocess.run(['node','--check','-'],input=script,text=True,capture_output=True)
    self.assertEqual(r.returncode,0,name+': '+r.stderr)
  panel=(ROOT/'ic_mo_panel.js').read_text();html=(ROOT/'futures-preview.html').read_text();self.assertNotIn(panel,html);self.assertIn('src="ic_mo_panel.js?v=brand-blue-text-20261202"',html)
 def test_chart_legend_separated_from_axis_units(self):
  future=(ROOT/'futures-preview.html').read_text()
  self.assertEqual(future.count("legend:{type:'scroll',top:0,left:12,right:12"),2)
  self.assertEqual(future.count('grid:{top:48,left:12,right:20'),2)
  self.assertNotIn("name:'手'",future)
  self.assertIn('持仓走势（手）',future);self.assertIn('选中日多/空对比（手）',future)
  margin=(ROOT/'margin.html').read_text();self.assertIn("const y=name=>({type:'value',name:''",margin)
  self.assertIn("const y=(name,color)=>({type:'value',name:''",margin)
  self.assertEqual(margin.count("legend:{type:'scroll',top:4,left:12,right:12"),2)
  cycle=(ROOT/'market-cycle.html').read_text();self.assertEqual(cycle.count("legend:{type:'scroll',top:4,left:12,right:12"),2)
  self.assertEqual(cycle.count('grid:{left:60,right:18,top:48,bottom:32}'),2)
  funds=(ROOT/'index.html').read_text();self.assertIn("gridIndex:0,min:0,name:''",funds);self.assertIn("gridIndex:1,scale:true,name:''",funds)
  self.assertIn('22 只 ETF（亿元） · 上证指数（点）',funds)
  self.assertIn('location.replace(u.href)',(ROOT/'preview.html').read_text())
 def test_compact_render_retains_data_and_simulation(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');let s=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={set:p=>PACK=p,render,expected,orderTable,putCosts};');const els={},c={Intl,Date,console,document:{getElementById:id=>els[id]||(els[id]={dataset:{}})},window:{uiEsc:s=>String(s??''),readJSON:async p=>JSON.parse(fs.readFileSync(p.split('?')[0]))}};vm.createContext(c);vm.runInContext(s,c);const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),original=JSON.stringify(p);c.qa.set(p);c.qa.render();const h=els.icDynamic.innerHTML,pos=c.qa.expected(p.close);const heads=h.match(/<header class="model-h">[\s\S]*?<\/header>/g)||[];assert(heads.length>=2);assert(!heads[0].includes('model-meta'));assert(!heads[1].includes('model-meta'));assert(heads[0].includes('IC 目标'));assert(heads[1].includes('MO Put 目标'));for(const t of ['历史已回刷','规则更新','等待2026','只执行差额','最近模拟执行','旧研究批次','未连接券商账户'])assert(!h.includes(t),t);assert(h.includes('收盘买卖'));assert(h.includes('保费与持仓详情'));assert(!h.includes('空仓新建参考'));assert.equal((pos.match(/class="model icmo-model simulation-pane"/g)||[]).length,2);assert.equal((pos.match(/class="kpi"/g)||[]).length,8);assert(pos.includes('（Delta '));assert(pos.includes('2026-12-01 · 15:00 · 收盘模拟'));for(const row of [...p.simulation.holdings.ic,...p.simulation.holdings.mo])assert(pos.includes(row.code));assert(!pos.includes('pending'));assert.equal(JSON.stringify(p),original);const buy=p.close.trades.filter(t=>t.asset==='option'&&t.quantity>0),cost=buy.reduce((a,t)=>a+t.quantity*(p.close.snapshot.options[t.code]?.close??t.price)*100,0);if(buy.length)assert(c.qa.putCosts(p.close).includes((cost/10000).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})));console.log('compact render, two panes, eight cells, data preserved')'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
 def test_iv_gate_blocks_all_new_buy_references_but_keeps_holdings_and_exits(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');const text=fs.readFileSync('ic_mo_panel.js','utf8');const s=text.replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={set:p=>PACK=p,canAddPut,putCosts,moThreshold,orderTable};');const c={Intl,Date,console,document:{getElementById:()=>({})},window:{uiEsc:s=>String(s??'')}};vm.createContext(c);vm.runInContext(s,c);const pack=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),original=JSON.stringify(pack);c.qa.set(pack);const f=c.qa,base=structuredClone(pack.close);base.snapshot.mo_iv_gate_enabled=true;base.rule_version=pack.policy.version;
function check(iv,allowed,want){const r=structuredClone(base);r.snapshot.atm_iv={value:iv};r.put.iv_gate={enabled:true,allowed,value:iv};const before=JSON.stringify(r),h=f.putCosts(r),next=f.moThreshold(r);assert.equal(f.canAddPut(r),want);assert.equal(h.includes('空仓新建参考'),want);if(!want){assert(!h.includes('理论 17 张'));assert(!h.includes('31.52 万'));assert(!h.includes('MO2701-P-5900'));assert(!next.includes('开始补保'));assert(!next.includes('Put 理论'));assert(h.includes('MO2612-P-6300'));assert(h.includes('到期情景'));assert(h.includes('保费与持仓详情'));}assert.equal(JSON.stringify(r),before);return r;}
for(const iv of [.30,.3402845445,null,undefined,NaN])check(iv,false,false);const ok=check(.299,true,true);check(.34,true,false);check(.29,false,false);
let missing=structuredClone(ok);delete missing.put.iv_gate;assert(!f.canAddPut(missing));assert(!f.putCosts(missing).includes('空仓新建参考'));
let trim=check(.34,false,false);trim.mo_target[trim.put.code]=20;trim.put.signal_nominal=5176000;assert(f.moThreshold(trim).includes('开始减保'));trim.trades=[{asset:'option',code:trim.put.code,quantity:-1,price:252.4,fee:10,tag:'delta_trim'}];assert(f.orderTable(trim,'close').includes('卖平 1 张'));assert(f.putCosts(trim).includes('卖 1 张'));
const legacy=structuredClone(base);legacy.rule_version='legacy';legacy.snapshot.date='2026-12-01';delete legacy.snapshot.mo_iv_gate_enabled;delete legacy.put.iv_gate;assert(f.canAddPut(legacy));assert.equal(JSON.stringify(pack),original);console.log('IV30 strict boundary/missing/mismatch/no-candidate/no-topup/held-valuation/exit verified, all inputs unchanged');'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
 def test_preview_advice_is_aligned_under_close_without_holdings(self):
  from tests.test_unified_signal_advice import UnifiedAdvice
  UnifiedAdvice('test_advice_rows_times_order_gate_and_no_preview_holdings').test_advice_rows_times_order_gate_and_no_preview_holdings()
if __name__=='__main__':unittest.main()
