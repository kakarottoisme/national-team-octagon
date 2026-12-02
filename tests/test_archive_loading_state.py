"""Archive loading must not masquerade as missing/zero or reset the live label."""
from pathlib import Path
import subprocess
import unittest
ROOT=Path(__file__).resolve().parents[1]
class ArchiveLoading(unittest.TestCase):
 def run_js(self,code):
  p=subprocess.run(['node','-'],input=code,cwd=ROOT,text=True,capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr)
 def test_pending_failed_empty_and_existing_are_distinct(self):
  s=(ROOT/'index.html').read_text();fn=s[s.index('function renderArchiveStatus()'):s.index('/* ===== Calendar selection:')]
  self.run_js("const assert=require('assert'),els={},document={getElementById:id=>els[id]||(els[id]={})},ARCHIVED=new Set(),archiveStatus={phase:'loading'};"+fn+"""
renderArchiveStatus();assert.equal(els.k4.innerHTML,'—');assert(!els.k4f.textContent.includes('暂无'));
archiveStatus.phase='error';renderArchiveStatus();assert.equal(els.k4.innerHTML,'—');assert(els.k4f.textContent.includes('失败'));
archiveStatus.phase='ready';renderArchiveStatus();assert.equal(els.k4.innerHTML,'0<small>天</small>');
ARCHIVED.add('2026-11-04');archiveStatus.phase='loading';renderArchiveStatus();assert.equal(els.k4.innerHTML,'1<small>天</small>');
archiveStatus.phase='error';renderArchiveStatus();assert.equal(els.k4.innerHTML,'1<small>天</small>');assert(els.k4f.textContent.startsWith('2026-11-04'));
""")
 def test_index_read_is_single_request_and_failure_keeps_old_dates(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('let historyInFlight=null;'):s.index('let refreshQueued=')]
  stub="const assert=require('assert'),fs=require('fs');let requests=0,resolveRequest,rejectRequest;const ARCHIVED=new Set(),archiveStatus={phase:'loading'};let H={};const pageNotice=()=>{},renderArchiveStatus=()=>{},uiNumber=v=>v==null?null:+v;const j=url=>{requests++;assert(url.includes('archive-index.json'));return new Promise((resolve,reject)=>{resolveRequest=resolve;rejectRequest=reject})};"
  self.run_js(stub+code+"(async()=>{const a=loadHist(),b=loadHist();assert.equal(requests,1);resolveRequest(JSON.parse(fs.readFileSync('data/archive-index.json')));await Promise.all([a,b]);assert.equal(ARCHIVED.size,21);assert.equal(archiveStatus.phase,'ready');const original=[...ARCHIVED];const c=loadHist();rejectRequest(Error('offline'));await c;assert.equal(archiveStatus.phase,'error');assert.deepEqual([...ARCHIVED],original);})().catch(e=>{console.error(e);process.exitCode=1});")
 def test_latest_label_and_options_not_rebuilt_unchanged(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('function fillSel()'):s.index('function completeMinuteArchive')]
  self.run_js("""const assert=require('assert');let writes=0,days=['2026-12-01','2026-12-02'];const TODAY='2026-12-02',uiEsc=String,fundsDates=()=>days;const sel={value:'live',dataset:{},options:[{value:'live',textContent:'最新行情 · 2026-12-02'}],set innerHTML(s){writes++;this.html=s;this.options=[{value:'live',textContent:'最新行情 · 2026-12-02'},{value:'2026-12-01'}]}};"""+code+"""
fillSel();assert(sel.html.includes('最新行情 · 2026-12-02'));const n=writes;fillSel();assert.equal(writes,n);sel.value='2026-12-01';fillSel();assert.equal(sel.value,'2026-12-01');assert.equal(writes,n);
""")
 def test_sum_does_not_render_pending_empty_archive(self):
  s=(ROOT/'index.html').read_text();self.assertIn("if(!ds.length&&archiveStatus.phase!=='ready')return;",s)
  self.assertNotIn('核验中',s)
if __name__=='__main__':unittest.main()
