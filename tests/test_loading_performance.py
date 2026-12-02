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
 def test_json_dedup_revalidate_and_fail_without_stale_substitution(self):
  source=(ROOT/'dashboard-tabs.js').read_text();a=source.index('  const jsonRequests');b=source.index('  const early=',a);code=source[a:b]
  stub=r'''const assert=require('assert');const location={origin:'https://test.example',href:'https://test.example/index.html'};const window={};window.top=window;let count=0,rejectNext=false,resolveRequest;const requests=[];const fetch=(url,options)=>{count++;requests.push({url,options});return new Promise((resolve,reject)=>{resolveRequest=()=>rejectNext?reject(Error('offline')):resolve({ok:true,json:async()=>({date:'2026-12-02'})})})};'''
  checks=r'''(async()=>{const a=window.dashboardReadJSON('data/x.json?t=1'),b=window.dashboardReadJSON('data/x.json?t=2');assert.strictEqual(a,b);assert.equal(count,1);resolveRequest();const d=await a;assert.equal(d.date,'2026-12-02');assert.equal(requests[0].options.cache,'no-cache');assert(!requests[0].url.includes('t='));assert.strictEqual(await window.dashboardReadJSON('data/x.json?t=3'),d);jsonRequests.get('https://test.example/data/x.json').at=0;rejectNext=true;const c=window.dashboardReadJSON('data/x.json?t=4');resolveRequest();await assert.rejects(c,/offline/);assert.equal(jsonRequests.size,0);console.log('inflight coalescing, stable URL and no stale-on-error');})().catch(e=>{console.error(e);process.exit(1)});'''
  self.node(stub+code+checks)
 def test_history_lazy_and_all_page_readers_wired(self):
  panel=(ROOT/'ic_mo_panel.js').read_text();self.assertNotIn('host.innerHTML=html;history();',panel)
  self.assertIn("window.icmoOpenHistory=()=>{window.uiPanel.open('expectedHistory');history();};",panel)
  self.assertIn('src="ic_mo_panel.js?v=cleanup-20261202"',(ROOT/'futures-preview.html').read_text())
  for page in ['index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html']:
   text=(ROOT/page).read_text();self.assertIn('dashboardReadJSON',text);self.assertIn('dashboard-tabs.js?v=cleanup-20261202',text)
   for code in re.findall(r'<script>(.*?)</script>',text,re.S):
    r=subprocess.run(['node','--check','-'],input=code,text=True,capture_output=True);self.assertEqual(r.returncode,0,page+r.stderr)
 def test_archive_check_off_critical_path_and_preserves_complete_validation(self):
  text=(ROOT/'index.html').read_text();self.assertIn('verifyArchives(candidates).catch',text)
  self.assertIn('completeMinuteArchive(doc,d)',text);self.assertIn('archiveChecks.get(d)',text)
  self.assertIn('Promise.all([loadHist(),loadBaseline(),loadLive()])',text)
  self.assertNotIn('await Promise.all(candidates.map',text)
  tabs=(ROOT/'dashboard-tabs.js').read_text();self.assertNotIn('#tb tr',tabs);self.assertNotIn('14000',tabs)
if __name__=='__main__':unittest.main()
