"""IC advice explains the changed rule from the matching prior close, without touching the ledger."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class IcAdviceReasons(unittest.TestCase):
    def test_rules_and_fallback(self):
        js = r'''const fs=require('fs'), vm=require('vm'), assert=require('assert');
const src=fs.readFileSync('ic_mo_panel.js','utf8').replace(
 'setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();',
 'globalThis.qa={set:p=>PACK=p,adviceRow};');
const ctx={Intl,Date,document:{getElementById:()=>({})},window:{uiEsc:String}};
vm.createContext(ctx);vm.runInContext(src,ctx);
const day='2026-12-18', prevDay='2026-12-17', fut='IC2706', held={[fut]:4};
const old={date:prevDay,futures:held,a:2,b:0,c:2,d:0};
const p={state:{futures:{[fut]:2}},history_live:[old],signal_history:[
 {phase:'preview',snapshot:{date:prevDay},ic_target:held,...old,c:-2},
 {phase:'close',snapshot:{date:day},ic_target:held,...old,c:0}
]};
const row=(patch={},prior=old,phase='close')=>{
 ctx.qa.set({...p,history_live:prior?[prior]:[]});
 return ctx.qa.adviceRow({a:2,b:0,c:0,d:0,model:2,ic_target:{[fut]:2},
   before_state:{futures:held},state_date:prevDay,snapshot:{date:day,index500:6477.868,ma250:6500},
   cinfo:{date:day,code:'IC2701',rate:.0995467512},trades:[{asset:'future',code:fut,quantity:-2}],...patch},'future',phase);
};
const expected='C 换月贴水：IC2701 年化贴水 9.95%，未达 10%，不再计入底仓';
for(const phase of ['close','preview']){
 const r=row({},old,phase);assert.equal(r.suggestion,'IC2706 · 卖平 2 手');assert.equal(r.reason,expected);
}
assert(row({cinfo:{date:day,code:'IC2701',rate:.09999999}}).reason.includes('略低于 10%'));
assert(row({cinfo:{date:prevDay,code:'IC2701',rate:.09}}).reason.includes('未记录'));
assert.equal(row({}, {...old,futures:{[fut]:6}}).reason,'本次信号未记录具体调仓原因');
assert(!row({},null).reason.includes('ABCD 目标'));
assert.equal(row({risk_reason:['回撤冷却'],model:4,c:2},old).reason,'回撤冷却');
const other={...old,c:0,a:4};
assert(row({cinfo:null},other).reason.includes('高于 6,000 点，进入减仓档'));
assert(row({cinfo:null,snapshot:{date:day,index500:6300,ma250:6500}}, {...old,b:2,c:0}).reason.includes('低于下轨 6,435.00 点'));
assert(row({cinfo:null,d_protection:{active:true,max_lots:2,raw_lots:4,applied_lots:2}},{...old,c:0,d:4}).reason.includes('临时最多 2 手'));
assert.equal(row({trades:[],ic_target:held}).suggestion,'暂无买卖');'''
        r = subprocess.run(['node', '-'], input=js, cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
