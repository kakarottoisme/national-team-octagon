"""Business-first main screens; rule and coverage details stay in guides."""
from pathlib import Path
import subprocess,unittest
ROOT=Path(__file__).resolve().parents[1]
class MainCopy(unittest.TestCase):
 def test_static_main_screens_and_versioned_entry(self):
  for name in ['index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html']:
   s=(ROOT/name).read_text();main=s[s.index('<main'):s.index('</main>')]
   for text in ['不混算','不相加','缺项未计入','申赎覆盖','不是概率','模拟执行仓位','未来窗口未满不计入']:
    self.assertNotIn(text,main,name)
   self.assertIn('口径说明',s,name)
   self.assertIn("'"+name+"':'clean-copy-20261202'",(ROOT/'dashboard.html').read_text())
  s=(ROOT/'margin.html').read_text();self.assertIn('flowCoverageDetail',s);self.assertIn('coverageNote:',s)
  cycle=(ROOT/'market-cycle.html').read_text();self.assertIn('cycleMethodStore',cycle);self.assertIn('固定因子满足比例',cycle)
  f=(ROOT/'futures-preview.html').read_text();self.assertIn('currentRuleDetails',f);self.assertIn('没有连接券商账户',f)
 def test_futures_main_rule_migration_and_numbers_unchanged(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');const src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={set:p=>PACK=p,render};');const elements={},ctx={Intl,Date,console,document:{getElementById:id=>elements[id]||(elements[id]={dataset:{}})},window:{uiEsc:s=>String(s??'')}};vm.createContext(ctx);vm.runInContext(src,ctx);const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),before=JSON.stringify(p);ctx.qa.set(p);ctx.qa.render();const main=elements.icDynamic.innerHTML;assert(!main.includes('模拟'));assert(!main.includes('变化条件'));assert(!main.includes('<div class="k">规则</div>'));assert(main.includes('当前判定'));assert(main.includes('当前持仓'));assert(main.includes('预判买卖'));assert(main.includes('保证金（12%）'));assert(main.includes('IC2612'));assert(elements.currentRuleDetails.innerHTML.includes('变化条件'));assert(elements.currentRuleDetails.innerHTML.includes('MO数量与滚动'));assert.equal(JSON.stringify(p),before);'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stderr)
if __name__=='__main__':unittest.main()
