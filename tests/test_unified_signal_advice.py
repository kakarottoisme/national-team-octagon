"""Unified advice presentation: same snapshot fields, no production mutation."""
from pathlib import Path
import subprocess
import unittest
ROOT=Path(__file__).resolve().parents[1]
class UnifiedAdvice(unittest.TestCase):
 def test_advice_rows_times_order_gate_and_no_preview_holdings(self):
  js=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={set:p=>PACK=p,render,orderTable,adviceTime,adviceRow};');
const els={},c={Intl,Date,console,document:{getElementById:id=>els[id]||(els[id]={dataset:{}})},window:{uiEsc:s=>String(s??'').replace(/</g,'&lt;')}};
vm.createContext(c);vm.runInContext(src,c);
const pack=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),before=JSON.stringify(pack),f=c.qa;f.set(pack);f.render();
const h=els.icDynamic.innerHTML;
assert(h.indexOf('收盘买卖')<h.indexOf('预判买卖'));assert(h.indexOf('预判买卖')<h.indexOf('当前持仓'));
assert(!h.includes('<h2>14:45预判信号</h2>'));assert(!h.includes('预判持仓'));assert(!h.includes('data-signal="preview"'));
for(const phase of ['close','preview']){
 const r=pack[phase],html=f.orderTable(r,phase);
 assert(html.includes('参考时间 '+f.adviceTime(r.reference_time)));assert(html.includes('建议时间 '+f.adviceTime(r.published_at)));
 assert.equal((html.match(/class="signal-advice-row"/g)||[]).length,2);assert(html.includes('<span class="advice-name">IC</span>'));assert(html.includes('<span class="advice-name">MO Put</span>'));
 assert(!/<\/?(?:table|thead|tbody|tr|th|td)\b/.test(html));assert(!html.includes('scroll-hint'));assert(!html.includes('class="tbx'));
 for(const asset of ['future','option']){const row=f.adviceRow(r,asset,phase);assert(html.includes(row.suggestion));assert(html.includes(row.reason));}
 assert(html.includes('暂无买卖'));assert(html.includes('数量及合约不变'));assert(html.includes('暂停买入/补仓'));
 assert(!html.includes('模拟参考价'));assert(!html.includes('调整前 → 目标'));
}
assert.equal(f.adviceTime(null),'待确认');assert.equal(f.adviceTime('bad'),'待确认');
assert(f.orderTable(null,'preview').includes('预判数据未就绪'));assert(f.orderTable(null,'close').includes('收盘数据未就绪'));
const p=structuredClone(pack.preview);p.trades=[{asset:'future',code:'IC2612',quantity:2,price:6500,tag:'signal_or_risk'},{asset:'option',code:'MO2612-P-6300',quantity:-1,price:200,tag:'delta_trim'}];
for(const phase of ['close','preview']){const html=f.orderTable(p,phase);assert(html.includes('IC2612 · 买开 2 手'));assert(html.includes('MO2612-P-6300 · 卖平 1 张'));assert(!html.includes('暂无买卖'));assert(html.includes('减少保护'));}
p.trades=[];p.attempts=[{requested:2,capacity:0}];assert(f.orderTable(p,'preview').includes('成交容量不足'));
p.attempts=[];p.snapshot.atm_iv={value:null};assert(f.orderTable(p,'preview').includes('隐波数据缺失'));
p.snapshot.atm_iv={value:.29};p.put.iv_gate={enabled:true,allowed:false,value:.29};assert(f.orderTable(p,'preview').includes('隐波校验未通过'));
assert.equal(JSON.stringify(pack),before);assert.equal((h.match(/class="model icmo-model simulation-pane"/g)||[]).length,2);
console.log('unified same row structure, both true times, two asset suggestions, no separate preview holdings, original gate and state retained');'''
  r=subprocess.run(['node','-'],input=js,cwd=ROOT,text=True,capture_output=True);self.assertEqual(r.returncode,0,r.stderr)
 def test_title_styles_and_versions(self):
  page=(ROOT/'futures-preview.html').read_text();panel=(ROOT/'ic_mo_panel.js').read_text()
  self.assertIn('<h2>策略信号</h2>',page);self.assertNotIn('<h2>收盘信号</h2>',page)
  self.assertNotIn('function previewHoldings(',panel);self.assertNotIn('function previewActions(',panel)
  self.assertIn('.signal-advice-lines{padding:0 16px 12px;display:grid;gap:8px}',page)
  self.assertNotIn('.signal-advice-table',page)
  self.assertIn('overflow-wrap:anywhere;font-size:var(--type-body)',page)
  self.assertIn('ic_mo_panel.js?v=brand-yellow-text-20261202',page)
  self.assertIn("'futures-preview.html':'brand-yellow-text-20261202'",(ROOT/'dashboard.html').read_text())
if __name__=='__main__':unittest.main()
