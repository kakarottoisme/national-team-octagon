"""Explain MO exits and unexecuted re-entry independently in preview advice."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PreviewPutRollReason(unittest.TestCase):
    def test_preview_roll_and_iv_reasons(self):
        script = r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.qa={adviceRow,orderTable};');
const c={Intl,Date,document:{getElementById:()=>({})},window:{uiEsc:s=>String(s)}};
vm.createContext(c);vm.runInContext(src,c);
const {adviceRow,orderTable}=c.qa;
const old='MO2612-P-6300',next='MO2701-P-5900',gateReason='近ATM隐波≥30%，暂停买入/补仓；减仓和退出照常';
const r={snapshot:{atm_iv:{value:.356151}},ic_target:{IC2612:4},mo_target:{},
  trades:[{asset:'option',code:old,quantity:-4,tag:'put_roll_or_flat'}],
  put:{reason:gateReason,iv_gate:{enabled:true,allowed:false,value:.356151,threshold:.30,reason:gateReason}}};
const saved=JSON.stringify(r),reason=z=>adviceRow(z,'option','preview').reason;
assert.equal(reason(r),'旧约临近到期；近 ATM 隐波估算 35.6%，未低于 30%，未买入新约');
assert(orderTable(r,'preview').includes('MO2612-P-6300 · 卖平 4 张'));
assert.equal(adviceRow(r,'option','close').reason,'Put 临近到期，滚动换约');
const edge=structuredClone(r);edge.snapshot.atm_iv.value=edge.put.iv_gate.value=.30;
assert(reason(edge).includes('30.0%，未低于 30%'));
const bad=structuredClone(r);bad.snapshot.atm_iv.crosscheck_disagrees=true;
assert(reason(bad).includes('隐波校验未通过'));assert(!reason(bad).includes('35.6%'));
const missing=structuredClone(r);missing.snapshot.atm_iv.value=missing.put.iv_gate.value=null;
assert(reason(missing).includes('隐波数据缺失'));
assert.equal(reason({...r,mo_target:{[old]:1}}),'旧约临近到期，尚未全部卖平，未买入新约');
assert.equal(reason({...r,ic_target:{}}),'IC 清仓，撤掉保护');
assert.equal(reason({...r,put:{...r.put,reason:'没有合格新约'}}),'旧约临近到期；未买入新约（没有合格新约）');
const rolled={...r,put:{iv_gate:{enabled:true,allowed:true,value:.28,threshold:.30}},snapshot:{options:{}},mo_target:{[next]:4},trades:[...r.trades,{asset:'option',code:next,quantity:4,price:200,tag:'put_buy'}]};
assert(reason(rolled).includes('滚动换约'));assert(!reason(rolled).includes('未买入新约'));
assert.equal(JSON.stringify(r),saved);
'''
        r = subprocess.run(['node', '-'], input=script, cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
