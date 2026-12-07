import json,re,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

class ABCDPresentation(unittest.TestCase):
 def test_uniform_leg_copy_and_missing_states(self):
  script=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync('futures-preview.html','utf8');let code=fs.readFileSync('ic_mo_panel.js','utf8');
code=code.replace("setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();",'globalThis.verify={set:p=>PACK=p,icCard};');
const ctx={document:{getElementById:()=>({})},window:{uiEsc:s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;')},Intl,Date,console};vm.createContext(ctx);vm.runInContext(code,ctx);
const pack=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),f=ctx.verify,saved=JSON.stringify(pack);f.set(pack);
const base=JSON.parse(JSON.stringify(pack.close));Object.assign(base,{a:2,b:0,c:2,d:0,d_pnl:0,d_need:303772.8,cool:0});Object.assign(base.snapshot,{index500:6496.361,ma250:7772.78});base.cinfo={rate:.226,date:'2026-11-20',code:'IC2612'};
const text=s=>s.replace(/<[^>]*>/g,' ').replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/\s+/g,' ');
const mainArticles=r=>f.icCard(r,'close').match(/<article class="leg">[\s\S]*?<\/article>/g);
const parts=r=>mainArticles(r).map(text);
const articles=mainArticles;
const hits=r=>articles(r).map(x=>(x.match(/class="rule-hit"/g)||[]).length);
const judgments=r=>mainArticles(r).map(x=>x.match(/<div class="k">当前判定<\/div><div class="v">(.*?)<\/div>/)[1]);
let rows=parts(base);assert.equal(rows.length,4);
assert.deepEqual(hits(base),[0,1,1,1]);assert.ok(judgments(base).every(text=>text&&!text.includes('rule-hit')));
assert.ok(articles(base)[0].includes('class="on"'));assert.ok(articles(base)[1].includes('<span class="rule-hit">指数 &lt; 下轨（MA250 × 0.99） → 0 手</span>'));
assert.ok(articles(base)[2].includes('<span class="rule-hit">≥10% → 2 手（计入底仓）</span>'));
assert.ok(articles(base)[3].includes('<span class="rule-hit">底仓为 0 或指数跌破下轨（MA250 × 0.99） → 0 手</span>'));
let above=structuredClone(base);above.snapshot.index500=8000;above.b=2;assert.ok(articles(above)[1].includes('<span class="rule-hit">指数 &gt; 上轨（MA250 × 1.01） → 2 手</span>'));assert.equal(hits(above)[1],1);
for(const [spot,b] of [[7772.78,0],[7772.78,2],[base.snapshot.ma250*1.01,0],[base.snapshot.ma250*.99,2]]){let x=structuredClone(base);x.snapshot.index500=spot;x.b=b;assert.equal(hits(x)[1],0);assert.ok(judgments(x)[1].includes('MA250'));assert.ok(parts(x)[1].includes('B 趋势 '+b+' 手'));}
for(const [c,rate,phrase] of [[2,.1,'≥10% → 2 手（计入底仓）'],[-2,.029,'&lt;3% → 2 手（扣除底仓）'],[0,.03,'其余 → 0 手']]){let x=structuredClone(base);x.c=c;x.cinfo.rate=rate;assert.ok(articles(x)[2].includes('<span class="rule-hit">'+phrase+'</span>'));assert.equal(hits(x)[2],1);}
let noData=structuredClone(base);noData.snapshot.index500=null;noData.snapshot.ma250=null;noData.a=null;noData.b=null;noData.c=null;noData.d=null;noData.d_pnl=null;noData.cinfo={};assert.deepEqual(hits(noData),[0,0,0,0]);assert.ok(judgments(noData).every(text=>text.includes('数据缺失')&&!text.includes('rule-hit')));
let initC=structuredClone(base);initC.c=0;initC.cinfo={};assert.equal(hits(initC)[2],0);assert.ok(judgments(initC)[2].includes('初始状态'));
let conflict=structuredClone(base);conflict.c=-2;assert.equal(hits(conflict)[2],0);
let gain=structuredClone(base);gain.snapshot.index500=8000;gain.d=2;gain.d_pnl=1000000;assert.equal(hits(gain)[3],1);assert.ok(articles(gain)[3].includes('<span class="rule-hit">重置后累计期货净盈利'));
const css=(html.match(/<style>[\s\S]*?<\/style>/g)||[]).join('');assert.ok(css.includes('--icmo-match-color:#3f6baf'));assert.ok(css.includes('.rule-hit'));assert.ok(!css.includes('.judgment-hit'));assert.ok(css.includes('.icmo-legs .blk .v{font-weight:400;color:var(--ink)}'));
for(const [i,row] of rows.entries()){assert.ok(row.includes('规则'));assert.ok(row.includes('当前判定'));assert.ok(!row.includes('变化条件'));assert.ok(!row.includes('现状'));assert.ok(!row.includes('下次变化'));}
assert.ok(rows[0].includes('中证500 6,496.361 → 2 手'));assert.ok(!rows[0].includes('指数 ≤ 6,000 → 4 手'));assert.ok(!rows[0].includes('/ IC'));assert.ok(!rows[0].includes('A4'));
assert.ok(rows[1].includes('MA250 7,772.78 · 上轨 7,850.51 · 本次下轨 7,695.05'));assert.ok(!rows[1].includes('低于下轨'));assert.ok(!rows[1].includes('两轨之间'));assert.ok(!rows[1].includes('B2'));
assert.ok(rows[2].includes('仅在到期换月时，按新近月年化贴水判定'));assert.ok(rows[2].includes('2026-11-20判定IC2612贴水 22.6% → 2 手'));assert.ok(articles(base)[2].includes('<div class="k">当前判定</div><div class="v">2026-11-20判定IC2612贴水 22.6% → 2 手<br>下次2026-12-18按新近月IC2701的贴水重判</div>'));assert.ok(!rows[2].includes('保持至下次'));assert.ok(!rows[2].includes('加2'));
assert.ok(rows[3].includes('当前判定 MA250 7,772.78 · 本次下轨 7,695.05 累计期货净盈利 0.00 万'));assert.ok(rows[3].includes('下一档 1 手：下次收盘不低于届时下轨，且累计期货净盈利 ≥ 30.38 万元'));assert.ok(!rows[3].includes('下次收盘指数 ≥'));assert.ok(!rows[3].includes('低于下轨 → 0 手'));
let nonzero=structuredClone(base);nonzero.d_pnl=120000;nonzero.d_need=180000;assert.ok(parts(nonzero)[3].includes('累计期货净盈利 ≥ 30.00 万元'));
for(const phase of ['close','preview']){const legs=parts(pack[phase]),lower=legs[1].match(/本次下轨 [\d,.]+/)[0];assert.ok(legs[3].includes(lower));}
for(const [spot,a] of [[5000,10],[5000.1,8],[5250,8],[5500,6],[6000,4],[6000.1,2],[9000,2]]){let r=structuredClone(base);r.a=a;r.snapshot.index500=spot;let arow=parts(r)[0];assert.ok(arow.includes('→ '+a+' 手'));}
let initial=structuredClone(base);initial.c=0;initial.cinfo={};assert.ok(parts(initial)[2].includes('尚无换月判定，初始状态 → 0 手'));
let negative=structuredClone(base);negative.c=-2;negative.cinfo.rate=.02;assert.ok(parts(negative)[2].includes('2026-11-20判定IC2612贴水 2.0% → 2 手'));assert.ok(parts(negative)[2].includes('底仓扣除项'));
let zero=structuredClone(base);zero.c=0;zero.cinfo.rate=.05;assert.ok(parts(zero)[2].includes('2026-11-20判定IC2612贴水 5.0% → 0 手'));
let rolled=structuredClone(base);delete rolled.snapshot.futures.IC2612;rolled.cinfo={date:'2026-12-18',code:'IC2701',rate:.12};assert.ok(parts(rolled)[2].includes('2026-12-18判定IC2701贴水 12.0% → 2 手'));assert.ok(parts(rolled)[2].includes('下次2027-01-15按新近月IC2703的贴水重判'));
rolled.snapshot.futures={};assert.ok(parts(rolled)[2].includes('数据缺失：到期日或新近月合约'));
let missing=structuredClone(base);missing.snapshot.index500=null;missing.snapshot.ma250=null;missing.a=null;missing.b=null;missing.c=null;missing.d=null;missing.d_pnl=null;missing.d_need=null;missing.cinfo={};rows=parts(missing);for(const row of rows){assert.ok(row.includes('待确认'));assert.ok(row.includes('数据缺失'));assert.ok(!row.includes('NaN'));assert.ok(!row.includes('undefined'));assert.ok(!row.includes('已达上限'));}
let missingNeed=structuredClone(base);missingNeed.snapshot.index500=8000;missingNeed.d_need=null;assert.ok(parts(missingNeed)[3].includes('数据缺失：下一档盈利门槛'));
let capped=structuredClone(base);capped.snapshot.index500=8000;capped.d=4;capped.d_need=null;assert.ok(parts(capped)[3].includes('已达本腿上限 4 手'));
let cold=structuredClone(base);cold.cool=12;assert.ok(parts(cold)[3].includes('回撤冷却中'));
assert.equal(JSON.stringify(pack),saved);for(const r of [base,negative,zero,initial]){const c=parts(r)[2];assert.ok(!/[加减+−]/.test(c));assert.ok(!/(?:C|→\s*)-2/.test(c));assert.ok(c.includes('C 换月贴水 '+Math.abs(r.c)+' 手'));}assert.ok(f.icCard(base,'close').includes('A2 · B0 · C2 · D0'));assert.ok(f.icCard(negative,'close').includes('A2 · B0 · C2 · D0 · C为底仓扣除项'));assert.ok(!html.includes('C加'));assert.ok(!html.includes('C减'));assert.ok(!html.includes('前日量≥500张'));assert.ok(html.includes('信号快照成交量≥500张'));assert.ok(parts(base)[2].includes('≥10% → 2 手（计入底仓）'));assert.ok(parts(base)[2].includes('<3% → 2 手（扣除底仓）'));assert.ok(parts(base)[2].includes('新近月'));assert.ok(!parts(base)[2].includes('结果为'));console.log('ABCD plain-quantity/negative-context/zero/missing/boundary/limit display verified; input unchanged');'''
  p=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True)
  self.assertEqual(p.returncode,0,p.stdout+p.stderr)

 def test_mo_rules_only_highlight_verified_matches(self):
  code=r'''const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync('ic_mo_panel.js','utf8').replace('setInterval(()=>{if(!document.hidden)render()},30000);window.refresh();','globalThis.verify={set:p=>PACK=p,moCard};');
const c={Intl,Date,document:{getElementById:()=>({})},window:{uiEsc:s=>String(s??'')}};vm.createContext(c);vm.runInContext(src,c);
const pack=JSON.parse(fs.readFileSync('data/ic_mo_strategy.json')),original=JSON.stringify(pack);c.verify.set(pack);
const card=c.verify.moCard,now=r=>card(r).match(/<div class="k">当前判定<\/div><div class="v">(.*?)<\/div>/)[1];
for(const phase of ['close','preview']){
 const r=pack[phase],html=card(r);
 assert(html.includes('调仓参考：')&&html.includes('本次权利金')&&html.includes('持仓详情'));
 assert(!/<div class="k">(?:现状|买入门槛|下次变化)<\/div>/.test(html));
 assert(now(r).includes('近ATM隐波')&&!now(r).includes('rule-hit'));
 const zero=structuredClone(r);zero.mo_target={};zero.before_state={...zero.before_state,options:{}};assert(now(zero).includes('调整前 0 → 操作后目标 0 张'));
 for(const target of [null,{'bad':null}]){const bad=structuredClone(r);bad.mo_target=target;assert(now(bad).includes('数据缺失'));}
}
const phase=(iv,allowed,crosscheck_disagrees=false)=>{
 const r=structuredClone(pack.close);r.snapshot.atm_iv={value:iv,crosscheck_disagrees};r.put.iv_gate={enabled:true,allowed,value:iv};return r;
};
const hit=(r,text)=>card(r).includes('<span class="rule-hit">'+text+'</span>');
assert(hit(phase(.29,true),'近ATM隐波 &lt;30% 才新增'));
assert(hit(phase(.30,false),'近ATM隐波 ≥30% 不新增'));
for(const r of [phase(null,false),phase(.31,false,true),phase(.29,false)])assert(!card(r).includes('class="rule-hit"'));
const rolling=phase(.29,true);rolling.rolling_exits=[rolling.put.code];assert(hit(rolling,'旧约剩余≤10天退出且不得补买'));assert(!hit(rolling,'近ATM隐波 &lt;30% 才新增'));
assert.equal(JSON.stringify(pack),original);
const css=fs.readFileSync('futures-preview.html','utf8');assert(css.includes('.icmo-put-body .blk .s .rule-hit'));assert(css.includes('.icmo-put-body :is(.strategy-rules,.strategy-judgment) .v{color:var(--ink)}'));'''
  out=subprocess.run(['node','-'],input=code,cwd=ROOT,text=True,capture_output=True)
  self.assertEqual(out.returncode,0,out.stderr)

if __name__=='__main__':unittest.main()
