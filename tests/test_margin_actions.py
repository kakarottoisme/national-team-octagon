"""One header guide and one coordinated refresh for the margin tab."""
from pathlib import Path
import subprocess,unittest
ROOT=Path(__file__).resolve().parents[1]
class MarginActions(unittest.TestCase):
 def test_one_guide_with_both_original_explanations(self):
  s=(ROOT/'margin.html').read_text()
  main=s[s.index('<main'):s.index('</main>')]
  self.assertNotIn('flowRefresh',s);self.assertNotIn('刷新份额',s)
  self.assertNotIn('flowGuide',s);self.assertNotIn('marginGuide',s)
  self.assertNotIn('section-actions',main.split('<div class="kpis" id="flowKpis">')[0])
  guide=s[s.index('id="combinedGuide"'):s.index('function observationWindow')]
  for text in ['ETF 份额与申赎','两融余额与指数','TOT_VOL','size_date','（当日份额 − 前一官方交易日份额）','两融余额 = 沪市 + 深市']:
   self.assertIn(text,guide)
  self.assertEqual(s.count('>口径说明</button>'),1)
  self.assertEqual(s.count('>刷新</button>'),1)
 def test_refresh_waits_for_both_modules_and_deduplicates(self):
  s=(ROOT/'margin.html').read_text();code=s[s.index('let combinedPending=null;'):s.index('let combinedVisible=')]
  setup="""const assert=require('assert');let doneMargin,doneFlows,mc=0,fc=0;const rb={},main={setAttribute(k,v){this[k]=v}},document={getElementById:id=>id==='rb'?rb:main};const refreshMargin=()=>{mc++;return new Promise(r=>doneMargin=r)},window={etfFlows:{refresh:()=>{fc++;return new Promise(r=>doneFlows=r)}}};"""
  checks="""(async()=>{const a=refreshCombined(),b=refreshCombined();assert.strictEqual(a,b);assert.equal(mc,1);assert.equal(fc,1);assert(rb.disabled);assert.equal(main['aria-busy'],'true');doneMargin();await Promise.resolve();assert(rb.disabled);doneFlows();await a;assert(!rb.disabled);assert.equal(rb.textContent,'刷新');assert.equal(main['aria-busy'],'false');const c=refreshCombined();assert.equal(mc,2);doneMargin();doneFlows();await c;})().catch(e=>{console.error(e);process.exitCode=1});"""
  r=subprocess.run(['node','-'],input=setup+code+checks,text=True,capture_output=True)
  self.assertEqual(r.returncode,0,r.stderr)
  self.assertIn('await refreshIndexReference()',s)
  self.assertIn("'margin.html':'combined-actions-20261202'",(ROOT/'dashboard.html').read_text())
if __name__=='__main__':unittest.main()
