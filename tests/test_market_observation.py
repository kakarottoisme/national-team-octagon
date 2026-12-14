"""Authorized page restructure, no data mutation or network."""
import json
from pathlib import Path
import re
import subprocess
import unittest
ROOT=Path(__file__).resolve().parents[1]

class Observation(unittest.TestCase):
 def test_names_overview_and_unavailable_full_market(self):
  s=(ROOT/'index.html').read_text()
  self.assertIn('<h1>盘面观察</h1>',s)
  for p in ['index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html']:
   self.assertIn('<span>盘面观察</span>',(ROOT/p).read_text())
   self.assertNotIn('<span>资金观察</span>',(ROOT/p).read_text())
  self.assertIn('<h3 id="nationalOverviewTitle">国家队分时数据</h3>',s)
  self.assertIn('<h3 id="marketOverviewTitle">大盘分时数据</h3>',s)
  self.assertNotIn('id="k4"',s);self.assertNotIn('calendarDays',s)
  self.assertIn('<h2>国家队分时走势</h2>',s);self.assertIn('<h2>大盘分时走势</h2>',s)
  self.assertIn('id="marketIntradayChart"',s);self.assertIn('id="marketDailyChart"',s)
  self.assertIn("d.code!=='883957'",s);self.assertIn('同花顺全A',s)
  self.assertNotIn('id="calendar',s)
  self.assertIn('#g>.c.sum{grid-column:auto',s)
  self.assertIn('grid-template-columns:repeat(4,minmax(0,1fr))',s)
 def test_all_inline_js_syntax(self):
  for p in ['index.html','dashboard.html']:
   for body in re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>',(ROOT/p).read_text(),re.S):
    if body.strip():
     r=subprocess.run(['node','--check'],input=body,text=True,capture_output=True)
     self.assertEqual(r.returncode,0,r.stderr)
 def test_last30_verified_dates_click_and_data_unchanged(self):
  s=(ROOT/'index.html').read_text();code=s.split('let sumRenderKey=null;',1)[1].split('/* 概览指标：',1)[0]
  js=r'''const assert=require('assert');let option,calls=0,click,selected;
const title={innerHTML:''},document={getElementById:()=>title};
const E=[['ETF','code']],COL=['#345'],V={axis:'#1f2733',grid:'#eee',sse:'#345'};
const uiNumber=v=>v==null?null:+v,compactHover=(_,dates,fields)=>({dates,fields}),pointNumber=String;
const sel={value:'live'},TODAY='2026-12-03',onSel=()=>selected=sel.value;
const H={},ARCHIVED=new Set(),archiveStatus={phase:'ready'};
for(let i=1;i<=45;i++){let d=new Date(Date.UTC(2026,9,i)).toISOString().slice(0,10);H[d]={'总成交额':i*10,'各组成交额':{'ETF':i*10},'上证收盘':3000+i,abnormal_turnover:i===17?null:{total_yi:i,groups_yi:{ETF:i}}};ARCHIVED.add(d)}
H['2026-12-03']={'总成交额':999,'各组成交额':{'ETF':999}};
const charts=Array(8);charts[7]={setOption:o=>{calls++;option=o},off:()=>{},on:(_,f)=>click=f};let sumRenderKey=null;
'''+code+r'''
let original=JSON.stringify(H);drawSum();assert.equal(option.xAxis[1].data.length,30);
assert.deepEqual(option.xAxis[1].data,[...ARCHIVED].sort().slice(-30));assert.equal(option.series[0].data[0],16);
assert.equal(option.legend.show,false);assert.equal(option.grid[0].top,8);
assert.equal(option.tooltip.fields[0].name,'异常成交额');assert.equal(option.tooltip.fields[0].data[0],16);assert.equal(option.series[0].data[1],null);
assert.equal(option.series[0].stack,'r');assert.equal(option.series[1].name,'上证指数');
assert(!option.xAxis[1].data.includes('2026-12-03'));drawSum();assert.equal(calls,1);
click({dataIndex:0});assert.equal(selected,option.xAxis[1].data[0]);assert.equal(JSON.stringify(H),original);console.log('ok');
'''
  r=subprocess.run(['node','-'],input=js,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stderr)
 def test_etf_headers_drop_member_line_without_losing_readouts(self):
  s=(ROOT/'index.html').read_text()
  code=s.split('function head(',1)[1].split('/* ===== Shared ETF percentage axis:',1)[0]
  js="const assert=require('assert'),uiNumber=v=>v==null?null:+v;function head("+code+r'''
const result=head('沪深300',5.79,-.53);
const row=html=>html.match(/<div class="es">(.*?)<\/div>/)[1].replace(/<[^>]*>/g,'');
assert(result.includes('沪深300'));assert(result.includes('-0.53%'));
assert.equal(row(result),'异常成交额 5.79亿');assert(!result.includes('同时点'));assert(!result.includes('class="m1"'));
assert.equal(row(head('沪深300',null,null)),'异常成交额 —');
assert.equal(row(head('沪深300',0,0)),'异常成交额 0.00亿');
assert.equal(row(head('沪深300',null,null,5,12.34)),'成交额 12.34亿 · 5分钟存档');
'''
  r=subprocess.run(['node','-'],input=js,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stderr)
 def test_eight_chart_subtitles_share_the_same_typography(self):
  s=(ROOT/'index.html').read_text()
  css=s.split('</head>',1)[0]
  self.assertRegex(css,r'#g>\.c>\.t :is\(\.es,\.cd\)\{font-size:var\(--type-sec-meta\);line-height:var\(--type-sec-meta-lh\);font-weight:400;')
  self.assertNotRegex(css,r'\.es\s+\.[kvu]\b[^\{]*\{[^}]*font-(?:size|weight)')
  self.assertNotRegex(css,r'\.etf-share\b[^\{]*\{[^}]*font-(?:size|weight)')
 def test_eighth_card_controls_height_and_end_labels_stay_inside(self):
  s=(ROOT/'index.html').read_text()
  self.assertIn('#g>.c>.ch{height:162px}',s)
  self.assertIn('height:var(--national-card-height,238px)',s)
  self.assertIn('new ResizeObserver(syncEtfCardHeight).observe',s)
  self.assertNotIn('min-height:122px',s);self.assertNotIn('min-height:144px',s)
  self.assertEqual(s.count("alignMinLabel:'left',alignMaxLabel:'right'"),2)
  self.assertIn("top:'54%',bottom:32",s)
  code='function syncEtfCardHeight('+s.split('function syncEtfCardHeight(',1)[1].split('new ResizeObserver',1)[0]
  js=r'''const assert=require('assert');let height=318,value='',writes=0;const g={querySelector:()=>({getBoundingClientRect:()=>({height})}),style:{getPropertyValue:()=>value,setProperty:(_,v)=>{value=v;writes++}}};'''+code+r'''syncEtfCardHeight();assert.equal(value,'318px');syncEtfCardHeight();assert.equal(writes,1);height=296;syncEtfCardHeight();assert.equal(value,'296px');'''
  r=subprocess.run(['node','-'],input=js,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stderr)
 def test_etf_chart_has_only_price_and_amount_with_time_axis(self):
  s=(ROOT/'index.html').read_text()
  code=s[s.index('async function decodeAbnormal('):s.index('function historicalSameTime(')]+s[s.index('function drawEtf('):s.index('function noMin(')]
  js=r'''const assert=require('assert'),fs=require('fs'),zlib=require('zlib');let option;
const E=Object.keys(JSON.parse(fs.readFileSync('data/archive-index.json')).records['2026-12-10'].abnormal_turnover.groups_yi).map(name=>[name]);
const V={barHi:'blue',barLo:'grey'},elements={};
const document={getElementById:id=>elements[id]||(elements[id]={style:{}})};
const uiNumber=v=>v==null?null:+v,etfPercentSeries=m=>m.p,etfPctAxis=()=>({min:-1,max:3}),adaptiveValueAxis=()=>({max:30});
const head=(...a)=>a,indexPointField=()=>({}),pointNumber=(v,p)=>v==null?'—':v.toFixed(p);
const compactHover=(chart,times,fields)=>({times,fields}),charts=E.map(()=>({setOption:o=>option=o}));
'''+code+r'''
(async()=>{
 const archive=JSON.parse(fs.readFileSync('data/archive-index.json'));
 const sample={t:['0930','0935','1300','1455','1500'],p:[1,1,1,1,1],a:[10,2,3,3,20]};
 const detail={total:2,excluded:new Set(['1300']),byTime:new Map([['0930',[9,1]],['0935',[1,1]],['1455',[4,-1]],['1500',[19,1]]])};
 assert.equal(drawEtf(0,sample,detail),2);
 assert.equal(option.series.length,2);
 assert.deepEqual(option.series[1].data.map(d=>d.value),sample.a);
 assert.deepEqual(option.series[1].data.map(d=>d.itemStyle.color),['blue','blue','grey','grey','blue']);
 const tip=option.tooltip.fields.at(-1);
 assert.equal(tip.format(tip.data[0],0),'1.00000');assert.equal(tip.format(tip.data[2],2),'不计入');assert.equal(tip.format(tip.data[3],3),'-1.00000');assert.equal(tip.format(tip.data[4],4),'1.00000');
 assert.equal(drawEtf(0,{...sample,interval_minutes:5},detail),null);
 assert.deepEqual(option.series[1].data.map(d=>d.value),sample.a);
 assert(option.series[1].data.every(d=>d.itemStyle.color==='grey'));
 const day='2026-12-10',row=archive.records[day].abnormal_turnover;
 const records=await decodeAbnormal(row);
 assert.equal(records.length,7);
 assert(Math.abs(records.reduce((s,r)=>s+r.total,0)-row.total_yi)<1e-9);
 for(const r of records){
  assert(Math.abs([...r.byTime.values()].reduce((s,p)=>s+p[1],0)-r.total)<1e-9);
  assert(r.byTime.has('0930'));assert(r.byTime.has('1500'));assert(!r.byTime.has('1300'));
  assert.deepEqual([...r.excluded],['1300']);
 }
})().catch(e=>{console.error(e);process.exitCode=1});
'''
  r=subprocess.run(['node','-'],input=js,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stderr)
 def test_turnover_legend_and_symbols_match_line_colors(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('function marketElapsedMinutes('):s.index('let refreshQueued=',1)]
  js=r'''const assert=require('assert');let option,view='live',marketRenderKey=null,marketLoadFailed=false;
const elements={},document={getElementById:id=>elements[id]||(elements[id]={}),querySelector:()=>({textContent:''})};
const row={five_t:['0930','0935'],five_cumulative_yi:[100,200],amount_yi:200,t:['0930','0935']},prior={five_t:['0930','0935'],five_cumulative_yi:[120,240]};
const MARKET={daily:{'2026-12-02':{amount_yi:240},'2026-12-03':{amount_yi:200}}},original=JSON.stringify(MARKET);
const marketSelection=()=>({day:'2026-12-03',row,daily:MARKET.daily['2026-12-03'],previous:'2026-12-02',prior,ratio:.9});
const uiNumber=v=>v==null?null:+v,pointNumber=String,compactHover=()=>({}),V={base:'#ddd',grid:'#eee'};
const marketCharts=[{setOption:o=>option=o},null];
'''+code+r'''drawMarket('2026-12-03');assert.equal(option.series.length,2);
for(const [i,color] of ['#3f6baf','#9a855b'].entries()){assert.equal(option.series[i].lineStyle.color,color);assert.equal(option.series[i].itemStyle.color,color);assert.equal(option.series[i].connectNulls,false);}
assert.deepEqual(option.series[0].data,[100,200]);assert.deepEqual(option.series[1].data,[120,240]);assert.equal(JSON.stringify(MARKET),original);
'''
  r=subprocess.run(['node','-'],input=js,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stderr)
 def test_other_page_edits_are_nav_only(self):
  for p in ['margin.html','futures-preview.html','risk-preview.html','market-cycle.html']:
   old=subprocess.check_output(['git','show','e93b243:'+p],cwd=ROOT,text=True)
   now=(ROOT/p).read_text();self.assertEqual(now,old.replace('<span>资金观察</span>','<span>盘面观察</span>'))

if __name__=='__main__':unittest.main()
