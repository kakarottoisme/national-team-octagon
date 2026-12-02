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
   self.assertIn("'"+name+"':'"+('restore-strategy-rules-20261202' if name=='futures-preview.html' else 'clean-copy-20261202')+"'",(ROOT/'dashboard.html').read_text())
  s=(ROOT/'margin.html').read_text();self.assertIn('flowCoverageDetail',s);self.assertIn('coverageNote:',s)
  cycle=(ROOT/'market-cycle.html').read_text();self.assertIn('cycleMethodStore',cycle);self.assertIn('固定因子满足比例',cycle)
  f=(ROOT/'futures-preview.html').read_text();self.assertNotIn('currentRuleDetails',f);self.assertIn('没有连接券商账户',f)
 def test_futures_strategy_rules_stay_on_main_and_numbers_unchanged(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');const src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={set:p=>PACK=p,render};');const elements={},ctx={Intl,Date,console,document:{getElementById:id=>elements[id]||(elements[id]={dataset:{}})},window:{uiEsc:s=>String(s??'')}};vm.createContext(ctx);vm.runInContext(src,ctx);const p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),before=JSON.stringify(p);ctx.qa.set(p);ctx.qa.render();const main=elements.icDynamic.innerHTML;assert(!main.includes('模拟'));assert(main.includes('变化条件'));assert(main.includes('<div class="k">规则</div>'));const legs=main.match(/<article class="leg">[\s\S]*?<\/article>/g);assert.equal(legs.length,4);for(const leg of legs){assert(leg.indexOf('规则')<leg.indexOf('当前判定'));assert(leg.indexOf('当前判定')<leg.indexOf('变化条件'));}assert(main.includes('当前判定'));assert(main.includes('当前持仓'));assert(main.includes('预判买卖'));assert(main.includes('保证金（12%）'));assert(main.includes('IC2612'));assert(main.includes('45 天 · 5% 虚值 · Delta 75%'));assert(main.includes('下次变化'));assert(main.includes('保费与持仓详情'));assert(!elements.currentRuleDetails);assert.equal(JSON.stringify(p),before);'''
  r=subprocess.run(['node','-e',script],cwd=ROOT,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stderr)
if __name__=='__main__':unittest.main()
