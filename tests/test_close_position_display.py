"""The holdings card projects close advice without rewriting execution/history."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ClosePosition(unittest.TestCase):
    def test_close_projection_switch_fifo_and_marks(self):
        js = r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={set:p=>PACK=p,render,expected,projectExpected};');
const elements={},c={Intl,Date,document:{getElementById:id=>elements[id]??={dataset:{}}},window:{uiEsc:s=>String(s??'')}};
vm.createContext(c);vm.runInContext(src,c);
const f=c.qa,p=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),original=JSON.stringify(p);
const prior=p.close;
const input={...p,simulation:{...p.simulation,holdings:{ic:[],mo:[]}}};
f.set(input);f.render();const html=elements.icDynamic.innerHTML.split('<h2>当前持仓</h2>')[1];
assert(html.includes(prior.snapshot.date+' · 15:00 · '+(prior.review?.execution==='same_close_model'?'按收盘模拟':'按收盘建议估算')));
for(const code of [...Object.keys(prior.ic_target),...Object.keys(prior.mo_target)])assert(html.includes(code));
assert(!f.expected(null).includes('空仓'));assert(f.expected(null).includes('暂无可用的收盘建议'));
assert.equal(f.projectExpected({...prior,mo_target:null}),null);
const r={snapshot:{date:'2026-12-08',asof:'2026-12-08T15:00:00+08:00',index1000:6000,
 futures:{IC2701:{close:6500,volume:1,settle:6498}},options:{'MO2612-P-6300':{close:0,volume:0,settle:110,delta:-.4}}},
 ic_target:{IC2701:3},mo_target:{'MO2612-P-6300':3},before_state:{futures:{IC2612:4},options:{'MO2612-P-6300':4}},
 expected:{ic:[{code:'IC2612',qty:4,batches:[{date:'2026-12-01',qty:4,price:6499}]}],mo:[{code:'MO2612-P-6300',qty:4,batches:[{date:'2026-12-02',qty:2,price:120},{date:'2026-12-03',qty:2,price:150}]}]},
 trades:[{asset:'future',code:'IC2612',quantity:-4,price:6510},{asset:'future',code:'IC2701',quantity:3,price:6501},{asset:'option',code:'MO2612-P-6300',quantity:-1,price:110}]};
const unchanged=JSON.stringify(r),o=f.projectExpected(r);
assert.equal(o.ic[0].code,'IC2701');assert.equal(o.ic[0].qty,3);assert.equal(o.ic[0].average,6501);assert.equal(o.ic[0].mark,6500);assert.equal(o.ic[0].batches[0].asof,r.snapshot.asof);
assert.equal(o.mo[0].average,140);assert.equal(o.mo[0].batches[0].qty,1);assert.equal(o.mo[0].value,33000);assert.equal(o.mo[0].unrealized,-9000);
const view=f.expected(r);assert(!view.includes('IC2612'));assert(view.includes('6,501.00（参考）'));assert(view.includes('46.80 万'));
const blank=structuredClone(r);blank.expected.mo=[];assert(f.expected(blank).includes('批次数据暂缺'));assert(!f.expected(blank).includes('空仓'));
const empty={...r,ic_target:{},mo_target:{}};assert.equal(f.projectExpected(empty).mo.length,0);assert(f.expected(empty).includes('空仓'));
const booked={...r,review:{execution:'same_close_model'},post_close_holdings:{...o,state_date:r.snapshot.date}};
booked.post_close_holdings.ic=[{...o.ic[0],average:6500,batches:[{qty:3,price:6500,asof:r.snapshot.asof}]}];
const bookedHtml=f.expected(booked);assert(bookedHtml.includes('按收盘模拟'));assert(bookedHtml.includes('6,500.00'));assert(!bookedHtml.includes('6,501.00'));
assert(f.expected({...booked,post_close_holdings:null}).includes('暂无可用'));
assert.equal(JSON.stringify(r),unchanged);assert.equal(JSON.stringify(p),original);
'''
        result = subprocess.run(['node', '-'], cwd=ROOT, input=js, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_zero_put_target_hides_details_but_keeps_premium(self):
        js = r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={set:p=>PACK=p,putCosts};');
const ctx={Intl,document:{getElementById:()=>null},window:{uiEsc:s=>String(s??'')}};
vm.createContext(ctx);vm.runInContext(src,ctx);ctx.qa.set({});
const code='MO2612-P-6300',r={snapshot:{date:'2026-12-08',index1000:6500,atm_iv:{value:.354},options:{[code]:{close:220,strike:6300,days:8,delta:-.36}}},put:{code,iv_gate:{enabled:true,allowed:false,value:.354}},mo_target:{},trades:[{asset:'option',code,quantity:-4,price:220}]};
for(const target of [{},{[code]:0}]){const html=ctx.qa.putCosts({...r,mo_target:target});assert(!html.includes('<details>'));assert(html.includes('本次权利金'));assert(html.includes('卖 4 张 · 回收 8.80 万'));}
const held=ctx.qa.putCosts({...r,mo_target:{[code]:1}});assert(held.includes('<summary>保费与持仓详情</summary>'));assert(held.includes(code));
const missing=ctx.qa.putCosts({...r,mo_target:{'MO2612-P-6200':1}});assert(!missing.includes('<details>'));
'''
        result = subprocess.run(['node', '-'], cwd=ROOT, input=js, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_page_and_script_revision_match(self):
        import re
        entry = (ROOT / 'dashboard.html').read_text()
        revision = re.search(r"'futures-preview\.html':'([^']+)'", entry)
        self.assertIsNotNone(revision)
        self.assertIn(f'ic_mo_panel.js?v={revision[1]}"', (ROOT / 'futures-preview.html').read_text())
