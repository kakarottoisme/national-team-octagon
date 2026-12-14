"""Offline navigation/request contracts: no data writes, network or timings fabricated."""
from pathlib import Path
import re,subprocess,unittest
ROOT=Path(__file__).resolve().parents[1]
class LoadingPerformance(unittest.TestCase):
 def node(self,script):
  r=subprocess.run(['node','-'],input=script,text=True,capture_output=True,cwd=ROOT)
  self.assertEqual(r.returncode,0,r.stdout+r.stderr)
 def test_switch_does_not_wait_for_data_or_size(self):
  source=(ROOT/'dashboard.html').read_text();code=source.split("'use strict';",1)[1].split("addEventListener('hashchange'",1)[0]
  stub=r'''const assert=require('assert');const listeners={},posted=[],timers=[];let clock=1000;
const window={};const location={origin:'https://test.example',href:'https://test.example/dashboard.html',search:'',hash:''},history={replaceState(){}};
const makeFrame=()=>({dataset:{},inert:true,attrs:{},classList:{s:new Set(),add(x){this.s.add(x)},remove(x){this.s.delete(x)}},setAttribute(k,v){this.attrs[k]=v},removeAttribute(k){delete this.attrs[k]},addEventListener(){},contentWindow:{postMessage(v){posted.push(v)}}});
const document={hidden:false,createElement:makeFrame,body:{append(){}},addEventListener(){}};const performance={now:()=>clock};const innerWidth=1440,innerHeight=900;
const addEventListener=(k,f)=>listeners[k]=f,setTimeout=(f,ms)=>{timers.push({f,ms})},clearTimeout=()=>{};
'''
  checks=r'''show('index.html');show('futures-preview.html');assert.equal(active,'futures-preview.html');assert.equal(frames['futures-preview.html'].ready,false);assert(frames['futures-preview.html'].frame.classList.s.has('active'));assert.equal(frames['index.html'].frame.inert,true);assert.equal(frames['futures-preview.html'].frame.inert,false);show('margin.html');assert.equal(active,'margin.html');show('index.html');assert.equal(active,'index.html');assert.equal(Object.keys(frames).length,3);console.log('unready switching is synchronous');'''
  self.node(stub+code+checks)
  self.assertIn("show(location.hash.slice(1));preloadNext();",source)
  self.node(stub+code+r'''show('index.html');preloadNext();assert.equal(Object.keys(frames).length,1);assert.equal(timers.length,3);
show('futures-preview.html');const futures=frames['futures-preview.html'];for(const timer of timers)timer.f();
assert.equal(Object.keys(frames).length,4);assert.strictEqual(frames['futures-preview.html'],futures);assert(!frames['margin.html']);assert.equal(active,'futures-preview.html');
const risk=frames['risk-preview.html'],source=risk.frame.contentWindow;listeners.message({origin:location.origin,source,data:{kind:'view-ready',page:'risk-preview.html',width:1440,height:900}});assert.equal(risk.ready,true);assert.equal(active,'futures-preview.html');
show('margin.html');const postClose=frames['margin.html'];assert.equal(new URL(postClose.frame.src).searchParams.get('v'),pageRevisions['margin.html']);show('risk-preview.html');assert.strictEqual(frames[active],risk);show('margin.html');assert.strictEqual(frames[active],postClose);assert.equal(Object.keys(frames).length,5);''')
  self.node(stub+code+r'''history.replaceState=(_,__,u)=>{location.href=u.href;location.search=u.search;location.hash=u.hash};show('etf-flows.html');assert.equal(active,'margin.html');assert.equal(new URL(frames['margin.html'].frame.src).searchParams.get('section'),'shareFlows');''')
 def test_json_dedup_revalidate_and_fail_without_stale_substitution(self):
  source=(ROOT/'dashboard-tabs.js').read_text();a=source.index('  const jsonRequests');b=source.index('  const early=',a);code=source[a:b]
  stub=r'''const assert=require('assert');const location={origin:'https://test.example',href:'https://test.example/index.html'};const window={};window.top=window;let count=0,rejectNext=false,resolveRequest;const requests=[],timers=[];const setTimeout=(fn,ms)=>{timers.push({fn,ms});return timers.length},clearTimeout=()=>{};const fetch=(url,options)=>{count++;requests.push({url,options});return new Promise((resolve,reject)=>{resolveRequest=()=>rejectNext?reject(Error('offline')):resolve({ok:true,json:async()=>({date:'2026-12-02'})})})};'''
  checks=r'''(async()=>{const a=window.dashboardReadJSON('data/x.json?t=1'),b=window.dashboardReadJSON('data/x.json?t=2');assert.strictEqual(a,b);assert.equal(count,1);resolveRequest();const d=await a;assert.equal(d.date,'2026-12-02');assert.equal(requests[0].options.cache,'no-cache');assert(!requests[0].url.includes('t='));assert.strictEqual(await window.dashboardReadJSON('data/x.json?t=3'),d);jsonRequests.get('https://test.example/data/x.json').at=0;rejectNext=true;const c=window.dashboardReadJSON('data/x.json?t=4');resolveRequest();await assert.rejects(c,/offline/);assert.equal(jsonRequests.size,0);rejectNext=false;const again=window.readJSON('data/x.json');resolveRequest();await again;const expiry=timers.filter(t=>t.ms===3000);assert.equal(expiry.length,2);expiry[0].fn();assert.equal(jsonRequests.size,1);expiry[1].fn();assert.equal(jsonRequests.size,0);console.log('inflight coalescing, stable URL and no stale-on-error');})().catch(e=>{console.error(e);process.exit(1)});'''
  self.node(stub+code+checks)
 def test_history_lazy_and_all_page_readers_wired(self):
  panel=(ROOT/'ic_mo_panel.js').read_text();self.assertNotIn('host.innerHTML=html;history();',panel)
  self.assertIn("window.icmoOpenHistory=()=>{window.uiPanel.open('expectedHistory');history();};",panel)
  self.assertIn('src="ic_mo_panel.js?v=',(ROOT/'futures-preview.html').read_text())
  for page in ['index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html']:
   text=(ROOT/page).read_text();self.assertIn('dashboard-tabs.js?v=',text);self.assertIn('window.readJSON||=' if page!='market-cycle.html' else 'window.dashboardReadJSON',text)
   for code in re.findall(r'<script>(.*?)</script>',text,re.S):
    r=subprocess.run(['node','--check','-'],input=code,text=True,capture_output=True);self.assertEqual(r.returncode,0,page+r.stderr)
 def test_archive_check_off_critical_path_and_preserves_complete_validation(self):
  text=(ROOT/'index.html').read_text();self.assertIn('applyArchiveIndex(index)',text)
  self.assertNotIn('scanArchives(',text);self.assertIn('minutes_sha256',text)
  self.assertIn('Promise.all([loadHist(),loadBaseline(),loadLive()])',text)
  self.assertNotIn('await Promise.all(candidates.map',text)
  tabs=(ROOT/'dashboard-tabs.js').read_text();self.assertNotIn('#tb tr',tabs);self.assertNotIn('14000',tabs)
 def test_content_observer_filters_canvas_and_only_resizes_changes(self):
  src=(ROOT/'dashboard-tabs.js').read_text();code=src[src.index('  window.dashboardObserveContent='):src.index('  const early=')]
  stub=r'''const assert=require('assert'),window={echarts:{getInstanceByDom:()=>chart}},listeners={},queue=[];let callback,resizeCallback,updates=0,resizes=0;const addEventListener=(k,f)=>listeners[k]=f,requestAnimationFrame=f=>queue.push(f);class MutationObserver{constructor(f){callback=f}observe(){}disconnect(){}}class ResizeObserver{constructor(f){resizeCallback=f}observe(){}disconnect(){}}const hint={classList:{contains:()=>true},hidden:false};const table={previousElementSibling:hint,scrollWidth:100,clientWidth:100},target={clientWidth:100,clientHeight:100},chart={getWidth:()=>100,getHeight:()=>100,resize(){resizes++}},main={querySelectorAll:s=>s==='.tbx'?[table]:[]};'''
  checks=r'''window.dashboardObserveContent(main,()=>updates++);queue.shift()();assert.equal(updates,1);assert.equal(hint.hidden,true);callback([{target:{closest:()=>({})}}]);assert.equal(queue.length,0);callback([{target:{closest:()=>null}}]);callback([{target:{closest:()=>null}}]);assert.equal(queue.length,1);queue.shift()();assert.equal(updates,2);resizeCallback([{target}]);assert.equal(resizes,0);target.clientWidth=120;table.scrollWidth=200;resizeCallback([{target}]);assert.equal(resizes,1);assert.equal(hint.hidden,false);'''
  self.node(stub+code+checks)
 def test_market_refresh_skips_unchanged_rebuild_and_date_lookup_equivalence(self):
  src=(ROOT/'market-cycle.html').read_text();self.assertIn("if(unchanged){if(market==='us')renderStatus(DATA.markets.us)",src)
  self.assertNotIn('all.findIndex(x=>x.date===r.date)',src)
  self.assertIn('const i=dateIndices.get(r.date)',src)
  self.node(r'''const assert=require('assert'),all=Array.from({length:500},(_,i)=>({date:'day'+i,close:100+Math.sin(i)*10})),rows=all.slice(-252),map=new Map(all.map((r,i)=>[r.date,i]));for(const n of [20,50,200]){const old=rows.map(r=>{const i=all.findIndex(x=>x.date===r.date);return i>=n-1?all.slice(i-n+1,i+1).reduce((s,r)=>s+r.close,0)/n:null}),next=rows.map(r=>{const i=map.get(r.date);return i>=n-1?all.slice(i-n+1,i+1).reduce((s,r)=>s+r.close,0)/n:null});assert.deepStrictEqual(old,next)}''')
 def test_live_etf_refresh_redraws_only_when_chart_inputs_change(self):
  source=(ROOT/'index.html').read_text()
  code=source[source.index('let refreshQueued='):source.index('let displayedView=')]
  stub=r'''const assert=require('assert');
const E=[['ETF','e']],INDEX_CODES=['i'],ARCHIVED=new Set(),ABNORMAL_VERSION='test'; let displayedAbnormal=null;const decodeAbnormal=async v=>v;
let busy=false,view='live',displayedView='live',TODAY='',LIVE,chartStatusSnapshot,H={},HIST_MINUTES;
const sel={options:[{}]},minuteCache=new Map();
const document={getElementById:()=>({style:{},setAttribute(){},classList:{remove(){}}})};
const marketState=()=>'',largeMinuteThreshold=()=>1,uiNumber=v=>v==null?null:+v,bj=()=>new Date('2026-12-04T09:00:00Z');
const loadMarket=async()=>{},loadHist=async()=>{},loadBaseline=async()=>{},loadLive=async()=>{},loadHistoricalOverview=async()=>{},sseRows=async()=>[];
let loadDirection=async()=>{},marketCalls=0,directionCalls=0;
const fillSel=()=>{},drawSum=()=>{},table=()=>{},drawMarket=()=>marketCalls++,drawDirection=()=>directionCalls++;
const pageNotice=message=>{throw Error(message)};
let chartCalls=0,statusCalls=0;
const drawEtf=()=>{chartCalls++},renderMarketStatus=()=>{statusCalls++};
LIVE={date:'20261204',updated:'2026-12-04 10:00:00',estimates:{ETF:2,合计:2},etfs:{e:{t:['1000'],p:[2],a:[2],pre:1}},index_minutes:{i:{date:'2026-12-04',interval_minutes:1,t:['1000'],p:[20]}}};
minuteCache.set('2026-12-03',{date:'2026-12-03',etfs:{e:{t:['1500'],p:[1],a:[1]}}});
'''
  checks=r'''(async()=>{
    let finishDirection;
    const slow=new Promise(resolve=>{finishDirection=resolve});loadDirection=()=>slow;
    await refresh();assert.equal(chartCalls,1);assert.equal(busy,false);assert.equal(directionCalls,0);assert.equal(marketCalls,1);
    finishDirection();await Promise.resolve();assert.equal(directionCalls,1);loadDirection=async()=>{};
    LIVE=JSON.parse(JSON.stringify(LIVE));LIVE.updated='2026-12-04 10:00:30';
    LIVE.index_minutes.i.collected_at='2026-12-04 10:00:30';
    await refresh();assert.equal(chartCalls,1);assert.equal(statusCalls,2);assert.equal(chartStatusSnapshot.updated,LIVE.updated);
    LIVE.index_minutes.i.p[0]=21;await refresh();assert.equal(chartCalls,2);
    LIVE.abnormal_version=ABNORMAL_VERSION;LIVE.abnormal_turnover={minutes_deflate:'fixture'};await refresh();assert.equal(chartCalls,3);
    view='2026-12-03';await refresh();assert.equal(chartCalls,4);
    view='live';await refresh();assert.equal(chartCalls,5);
    LIVE.etfs.e.p[0]=4;await refresh();assert.equal(chartCalls,6);
  })().catch(e=>{console.error(e);process.exit(1)});'''
  self.node(stub+code+checks)
 def test_members_load_only_on_demand_and_do_not_block_other_panels(self):
  source=(ROOT/'margin.html').read_text()
  code=source[source.index('let combinedPending='):source.index('function openCombinedGuide()')]
  runtime=(ROOT/'dashboard-tabs.js').read_text()
  self.assertNotIn('preview-data/official/futures/',runtime)
  stub=r'''const assert=require('assert');let observer,now=0,historyReads=0,marginReads=0,flowReads=0;const listeners={},button={setAttribute(){},addEventListener(_,fn){listeners.anchor=fn}};
const document={hidden:false,getElementById:()=>button,querySelector:()=>button,addEventListener(){}};
const parent={},location={search:'',hash:'',origin:'https://test.example'},Date={now:()=>now};
const addEventListener=(key,fn)=>{listeners[key]=fn},setInterval=()=>{};
const IntersectionObserver=class{constructor(fn){observer=fn}observe(){}};
const window={IntersectionObserver,memberHoldings:{refresh(){historyReads++;return new Promise(()=>{})}},etfFlows:{refresh(){flowReads++;return Promise.resolve()}}};
const refreshMargin=async()=>{marginReads++},refreshCollateral=async()=>{};
'''
  checks=r'''(async()=>{await refreshCombined();assert.equal(historyReads,0);assert.equal(marginReads,1);assert.equal(flowReads,1);
  const visible=(visible)=>listeners.message({source:parent,origin:location.origin,data:{kind:'view-visibility',page:'margin.html',visible}});
  observer([{isIntersecting:true}]);assert.equal(historyReads,0);visible(true);assert.equal(historyReads,1);await combinedPending;assert(!button.disabled);
  visible(false);now=refreshInterval*2;refreshCombinedIfVisible();assert.equal(historyReads,1);
  observer([{isIntersecting:false}]);visible(true);assert.equal(historyReads,1);await refreshCombined(true);assert.equal(historyReads,2);
  })().catch(e=>{console.error(e);process.exit(1)});'''
  self.node(stub+code+checks)
 def test_direction_archive_requested_only_for_missing_historical_date(self):
  source=(ROOT/'index.html').read_text();code=source[source.index('let directionPending='):source.index('function drawDirection(')]
  stub=r'''const assert=require('assert'),requests=[];let DIRECTION=null,DIRECTION_HISTORY=null,directionLoadFailed=false;
const j=async(url)=>{requests.push(url.split('?')[0]);return url.includes('_history')?{schema:'all-a-direction-history-1',days:{'2026-11-20':{}}}:{schema:'all-a-direction-summary-1',days:{'2026-12-04':{}}}};
'''
  checks=r'''(async()=>{await loadDirection('live');await loadDirection('2026-12-04');assert.deepEqual(requests,['./data/market_direction_summary.json','./data/market_direction_summary.json']);
  await Promise.all([loadDirection('2026-11-20'),loadDirection('2026-11-20')]);assert.equal(requests.filter(x=>x.includes('_history')).length,1);assert(DIRECTION_HISTORY.days['2026-11-20']);
  })().catch(e=>{console.error(e);process.exit(1)});'''
  self.node(stub+code+checks)
 def test_shared_type_and_observer_entry_all_pages(self):
  css=(ROOT/'dashboard-shell.css').read_text();self.assertIn('font-size:14px;line-height:20px;font-weight:400',css);self.assertIn('.scroll-hint[hidden]{display:none}',css)
  for page in ('index.html','margin.html','futures-preview.html','risk-preview.html'):
   src=(ROOT/page).read_text();self.assertIn('window.dashboardObserveContent(main,update)',src);self.assertNotIn('new MutationObserver(()=>{update();observeCharts()})',src)
  text=(ROOT/'market-cycle.html').read_text();self.assertGreater(text.rfind('dashboard-shell.css'),text.index('</style>'))
if __name__=='__main__':unittest.main()
