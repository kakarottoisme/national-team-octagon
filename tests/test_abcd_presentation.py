import json,re,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

class ABCDPresentation(unittest.TestCase):
 def test_uniform_leg_copy_and_missing_states(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync('futures-preview.html','utf8');let code=html.split('/* Only the current-signal and estimated-holdings host. Member/ranking modules are untouched. */')[1].split('</script>')[0];
code=code.replace("setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();",'globalThis.verify={set:p=>PACK=p,icCard,nextA,nextB};');
const ctx={document:{getElementById:()=>({})},window:{uiEsc:s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;')},Intl,Date,console};vm.createContext(ctx);vm.runInContext(code,ctx);
const pack=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),f=ctx.verify,saved=JSON.stringify(pack);f.set(pack);
const base=JSON.parse(JSON.stringify(pack.close));Object.assign(base,{a:2,b:0,c:2,d:0,d_pnl:0,cool:0});Object.assign(base.snapshot,{index500:6496.361,ma250:7772.78});base.cinfo={rate:.226,date:'2026-11-20',code:'IC2612'};
const text=s=>s.replace(/<[^>]*>/g,' ').replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/\s+/g,' ');
const parts=r=>f.icCard(r,'close').match(/<article class="leg">[\s\S]*?<\/article>/g).map(text);
let rows=parts(base);assert.equal(rows.length,4);
for(const row of rows){assert.ok(row.includes('规则'));assert.ok(row.includes('当前判定'));assert.ok(row.includes('变化条件'));assert.ok(!row.includes('现状'));assert.ok(!row.includes('下次变化'));}
assert.ok(rows[0].includes('中证500 6,496.361 → 2 手'));assert.ok(rows[0].includes('指数 ≤ 6,000 → 4 手'));assert.ok(!rows[0].includes('/ IC'));assert.ok(!rows[0].includes('A4'));
assert.ok(rows[1].includes('低于下轨 → 0 手'));assert.ok(rows[1].includes('指数 >'));assert.ok(!rows[1].includes('B2'));
assert.ok(rows[2].includes('判定贴水 22.6% → 2 手'));assert.ok(rows[2].includes('判定日期 2026-11-20'));assert.ok(rows[2].includes('到期换月'));assert.ok(!rows[2].includes('加2'));
assert.ok(rows[3].includes('低于下轨 → 0 手'));assert.ok(rows[3].includes('且'));assert.ok(!rows[3].includes('先满足'));
for(const [spot,a] of [[5000,10],[5000.1,8],[5250,8],[5500,6],[6000,4],[6000.1,2],[9000,2]]){let r=structuredClone(base);r.a=a;r.snapshot.index500=spot;let arow=parts(r)[0];assert.ok(arow.includes('→ '+a+' 手'));}
for(const b of [0,2]){let r=structuredClone(base);r.b=b;r.snapshot.index500=r.snapshot.ma250;let brow=parts(r)[1];assert.ok(brow.includes('两轨之间，沿用 → '+b+' 手'));}
let initial=structuredClone(base);initial.c=0;initial.cinfo={};assert.ok(parts(initial)[2].includes('尚无换月判定，初始状态 → 0 手'));
let negative=structuredClone(base);negative.c=-2;negative.cinfo.rate=.02;assert.ok(parts(negative)[2].includes('判定贴水 2.0% → 2 手'));assert.ok(parts(negative)[2].includes('底仓扣除项'));
let zero=structuredClone(base);zero.c=0;zero.cinfo.rate=.05;assert.ok(parts(zero)[2].includes('判定贴水 5.0% → 0 手'));
let missing=structuredClone(base);missing.snapshot.index500=null;missing.snapshot.ma250=null;missing.a=null;missing.b=null;missing.c=null;missing.d=null;missing.d_pnl=null;missing.d_need=null;missing.cinfo={};rows=parts(missing);for(const row of rows){assert.ok(row.includes('待确认'));assert.ok(row.includes('数据缺失'));assert.ok(!row.includes('NaN'));assert.ok(!row.includes('undefined'));assert.ok(!row.includes('已达上限'));}
let missingNeed=structuredClone(base);missingNeed.snapshot.index500=8000;missingNeed.d_need=null;assert.ok(parts(missingNeed)[3].includes('数据缺失：下一档盈利门槛'));
let capped=structuredClone(base);capped.snapshot.index500=8000;capped.d=4;capped.d_need=null;assert.ok(parts(capped)[3].includes('已达本腿上限 4 手'));
let cold=structuredClone(base);cold.cool=12;assert.ok(parts(cold)[3].includes('回撤冷却中'));
assert.equal(JSON.stringify(pack),saved);for(const r of [base,negative,zero,initial]){const c=parts(r)[2];assert.ok(!/[加减+−]/.test(c));assert.ok(!/(?:C|→\s*)-2/.test(c));assert.ok(c.includes('C 换月贴水 '+Math.abs(r.c)+' 手'));}assert.ok(f.icCard(base,'close').includes('A2 · B0 · C2 · D0'));assert.ok(f.icCard(negative,'close').includes('A2 · B0 · C2 · D0 · C为底仓扣除项'));assert.ok(!html.includes('C加'));assert.ok(!html.includes('C减'));assert.ok(!html.includes('前日量≥500张'));assert.ok(html.includes('信号快照成交量≥500张'));assert.ok(parts(base)[2].includes('≥10% → 2 手（计入底仓）'));assert.ok(parts(base)[2].includes('<3% → 2 手（扣除底仓）'));assert.ok(parts(base)[2].includes('新近月'));assert.ok(!parts(base)[2].includes('结果为'));console.log('ABCD plain-quantity/negative-context/zero/missing/boundary/limit display verified; input unchanged');'''
  p=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True)
  self.assertEqual(p.returncode,0,p.stdout+p.stderr)

if __name__=='__main__':unittest.main()
