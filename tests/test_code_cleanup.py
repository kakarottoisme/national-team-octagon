"""Single-source cleanup contracts; no network, collectors or data writes."""
from pathlib import Path
import subprocess,unittest
ROOT=Path(__file__).resolve().parents[1]
class CodeCleanup(unittest.TestCase):
 def test_legacy_redirects_have_no_old_collectors(self):
  for name,page in [('preview.html','index.html'),('margin-preview.html','margin.html'),('flows-preview.html','margin.html')]:
   s=(ROOT/name).read_text()
   self.assertIn('location.replace(u.href)',s);self.assertIn("u.hash='"+page+"'",s)
   for dead in ['echarts','localStorage','setInterval','fetch(']:self.assertNotIn(dead,s)
   self.assertLess(len(s.encode()),700)
 def test_shared_css_and_panel_are_single_source(self):
  css=(ROOT/'dashboard-base.css').read_text()
  self.assertIn('Reviewed shared UI',css)
  for p in ['index.html','margin.html','futures-preview.html','risk-preview.html']:
   s=(ROOT/p).read_text();self.assertNotIn('Reviewed shared UI',s)
   self.assertEqual(s.count('href="dashboard-base.css?v=cleanup-20261202"'),1)
   self.assertLess(s.index('dashboard-base.css'),s.index('href="dashboard-shell.css"'))
  panel=(ROOT/'ic_mo_panel.js').read_text();s=(ROOT/'futures-preview.html').read_text()
  self.assertNotIn(panel,s);self.assertEqual(s.count('src="ic_mo_panel.js?v='),1)
 def test_archive_sweeps_share_inflight_validation(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('const archiveChecks=new Map()'):s.index('async function loadHist()')]
  stub="""const assert=require('assert');let requests=0;const wait=[];const TODAY=null,ARCHIVED=new Set(),archiveStatus={phase:'loading'};let archiveCandidateDates=[];const completeMinuteArchive=(doc,d)=>doc.date===d&&doc.valid;const j=u=>{requests++;return new Promise(resolve=>wait.push(resolve))};"""
  checks="""(async()=>{const a=verifyArchives(['good','bad']),b=verifyArchives(['good','bad']);assert.strictEqual(a,b);assert.equal(requests,2);wait[0]({date:'good',valid:true});wait[1]({date:'bad',valid:false});await a;assert.deepEqual([...ARCHIVED],['good']);assert.equal(archiveSweep,null);assert.equal(minuteCache.size,2);})().catch(e=>{console.error(e);process.exitCode=1});"""
  r=subprocess.run(['node','-'],input=stub+code+checks,text=True,capture_output=True)
  self.assertEqual(r.returncode,0,r.stderr)
 def test_dead_kpi_work_removed_and_unchanged_risk_guarded(self):
  s=(ROOT/'index.html').read_text();k=s[s.index('function kpi('):s.index('/* ===== Calendar selection:')]
  for name in ['tailTxt','todayTail','totF','progs']:self.assertNotIn(name,k)
  self.assertIn('alignedTotal/dens.reduce((a,b)=>a+b,0)',k)
  r=(ROOT/'risk-preview.html').read_text();self.assertIn('JSON.stringify(DATA)===JSON.stringify(d)',r)
  self.assertIn('if(!unchanged){renderGroups();render();}',r)
if __name__=='__main__':unittest.main()
