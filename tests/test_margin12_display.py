"""IC margin card uses 12%, without altering production state or risk policy."""
from pathlib import Path
import subprocess,unittest
ROOT=Path(__file__).resolve().parents[1]
class Margin12(unittest.TestCase):
 def test_margin_math_zero_missing_multiple_contracts_and_render(self):
  js=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');const src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={set:p=>PACK=p,displayedMargin,expected,projectExpected};');const c={Intl,Date,console,document:{getElementById:()=>({})},window:{uiEsc:s=>String(s??'')}};vm.createContext(c);vm.runInContext(src,c);const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),original=JSON.stringify(p),f=c.qa;f.set(p);assert.equal(f.displayedMargin([{qty:4,mark:6505,margin:780600}]),624480);assert.equal(f.displayedMargin([]),0);assert.equal(f.displayedMargin([{qty:0,mark:null}]),0);for(const mark of [null,undefined,NaN,0,-1])assert.equal(f.displayedMargin([{qty:4,mark}]),null);assert.equal(f.displayedMargin([{qty:2,mark:6000},{qty:3,mark:6500}]),756000);const value=f.displayedMargin(f.projectExpected(p.close).ic),h=f.expected(p.close);assert(h.includes('保证金（12%）'));assert(!h.includes('保证金（15%）'));assert(h.includes((value/10000).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})+' 万'));assert.equal(JSON.stringify(p),original);console.log('margin12 true calculation, missing/zero/multi-contract and read-only rendering passed');'''
  r=subprocess.run(['node','-e',js],cwd=ROOT,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stderr)
 def test_script_and_entry_revisions_and_risk_explanation(self):
  s=(ROOT/'futures-preview.html').read_text();d=(ROOT/'dashboard.html').read_text()
  self.assertIn('ic_mo_panel.js?v=advice-lines-20261202',s)
  self.assertIn("'futures-preview.html':'advice-lines-20261202'",d)
  self.assertIn('15%保证金风控基准',s);self.assertIn('200×12%估算',s)
if __name__=='__main__':unittest.main()
