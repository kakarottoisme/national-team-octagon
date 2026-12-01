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
 def test_all_inline_scripts_parse_and_panel_is_synced(self):
  for name in PAGES:
   parser=Scripts();parser.feed((ROOT/name).read_text())
   for script in parser.scripts:
    r=subprocess.run(['node','--check','-'],input=script,text=True,capture_output=True)
    self.assertEqual(r.returncode,0,name+': '+r.stderr)
  panel=(ROOT/'ic_mo_panel.js').read_text();html=(ROOT/'futures-preview.html').read_text();self.assertIn(panel,html)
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
  self.assertIn('上下图：成交额（亿元）/上证指数（点）',funds)
  self.assertIn('legend:{type:"scroll",top:0',(ROOT/'preview.html').read_text())
 def test_compact_render_retains_data_and_simulation(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');let s=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={set:p=>PACK=p,render,expected,orderTable,putCosts};');const els={},c={Intl,Date,console,document:{getElementById:id=>els[id]||(els[id]={dataset:{}})},window:{uiEsc:s=>String(s??''),readJSON:async p=>JSON.parse(fs.readFileSync(p.split('?')[0]))}};vm.createContext(c);vm.runInContext(s,c);const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),original=JSON.stringify(p);c.qa.set(p);c.qa.render();const h=els.icDynamic.innerHTML,pos=c.qa.expected(p.close);const heads=h.match(/<header class="model-h">[\s\S]*?<\/header>/g)||[];assert(heads.length>=2);assert(!heads[0].includes('model-meta'));assert(!heads[1].includes('model-meta'));assert(heads[0].includes('IC 目标'));assert(heads[1].includes('MO Put 目标'));for(const t of ['历史已回刷','规则更新','等待2026','只执行差额','最近模拟执行','旧研究批次','未连接券商账户'])assert(!h.includes(t),t);assert(h.includes('收盘买卖'));assert(h.includes('保费与新建参考'));assert.equal((pos.match(/class="model icmo-model simulation-pane"/g)||[]).length,2);assert.equal((pos.match(/class="kpi"/g)||[]).length,8);assert(pos.includes('（Delta '));assert(pos.includes('2026-12-01 · 15:00 · 收盘模拟'));for(const row of [...p.simulation.holdings.ic,...p.simulation.holdings.mo])assert(pos.includes(row.code));assert(!pos.includes('pending'));assert.equal(JSON.stringify(p),original);const buy=p.close.trades.filter(t=>t.asset==='option'&&t.quantity>0),cost=buy.reduce((a,t)=>a+t.quantity*(p.close.snapshot.options[t.code]?.close??t.price)*100,0);if(buy.length)assert(c.qa.putCosts(p.close).includes((cost/10000).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})));console.log('compact render, two panes, eight cells, data preserved')'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
if __name__=='__main__':unittest.main()
