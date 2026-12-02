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
renderArchiveStatus();assert.equal(els.k4.innerHTML,'核验中');assert(!els.k4f.textContent.includes('暂无'));
archiveStatus.phase='error';renderArchiveStatus();assert.equal(els.k4.innerHTML,'—');assert(els.k4f.textContent.includes('失败'));
archiveStatus.phase='ready';renderArchiveStatus();assert.equal(els.k4.innerHTML,'0<small>天</small>');
ARCHIVED.add('2026-11-04');archiveStatus.phase='loading';renderArchiveStatus();assert.equal(els.k4.innerHTML,'1<small>天</small>');
archiveStatus.phase='error';renderArchiveStatus();assert.equal(els.k4.innerHTML,'1<small>天</small>');assert(els.k4f.textContent.startsWith('2026-11-04'));
""")
 def test_scan_commits_once_and_retries_failed_reads(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('const archiveChecks=new Map()'):s.index('async function loadHist()')]
  stub="""const assert=require('assert');let requests=0,fail=true,pending=[];const TODAY=null,ARCHIVED=new Set(),archiveStatus={phase:'loading'};let archiveCandidateDates=[];const completeMinuteArchive=(d,date)=>d.date===date&&d.valid;const j=url=>{requests++;return new Promise((resolve,reject)=>pending.push({resolve,reject}))};"""
  self.run_js(stub+code+"""
(async()=>{const p=verifyArchives(['a','b']);pending.shift().resolve({date:'a',valid:true});await Promise.resolve();assert.equal(ARCHIVED.size,0);assert.equal(archiveStatus.phase,'loading');pending.shift().reject(Error('timeout'));await p;assert.deepEqual([...ARCHIVED],['a']);assert.equal(archiveStatus.phase,'error');assert(!archiveChecks.has('b'));const q=verifyArchives(['b']);assert.equal(requests,3);pending.shift().resolve({date:'b',valid:true});await q;assert.equal(archiveStatus.phase,'ready');assert.deepEqual([...ARCHIVED],['a','b']);})().catch(e=>{console.error(e);process.exitCode=1});
""")
 def test_latest_label_and_options_not_rebuilt_unchanged(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('function fillSel()'):s.index('function completeMinuteArchive')]
  self.run_js("""const assert=require('assert');let writes=0,days=['2026-12-01','2026-12-02'];const TODAY='2026-12-02',uiEsc=String,fundsDates=()=>days;const sel={value:'live',dataset:{},options:[{value:'live',textContent:'最新行情 · 2026-12-02'}],set innerHTML(s){writes++;this.html=s;this.options=[{value:'live',textContent:'最新行情 · 2026-12-02'},{value:'2026-12-01'}]}};"""+code+"""
fillSel();assert(sel.html.includes('最新行情 · 2026-12-02'));const n=writes;fillSel();assert.equal(writes,n);sel.value='2026-12-01';fillSel();assert.equal(sel.value,'2026-12-01');assert.equal(writes,n);
""")
 def test_sum_does_not_render_pending_empty_archive(self):
  s=(ROOT/'index.html').read_text();self.assertIn("if(!ds.length&&archiveStatus.phase!=='ready')return;",s)
  self.assertIn("pending?' · 分时存档待核验':' · 无数据'",s)
if __name__=='__main__':unittest.main()
