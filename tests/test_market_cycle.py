"""Offline rule and integration tests. Fixtures are synthetic, never market data."""
import datetime as dt
from pathlib import Path
import json
import math
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import market_cycle as m

ROOT=Path(__file__).resolve().parents[1]

def series(n=350):
    return [{'date':(dt.date(2025,1,1)+dt.timedelta(days=i)).isoformat(),'close':100+i*.07+math.sin(i/8)*3} for i in range(n)]

class CycleTests(unittest.TestCase):
    def test_features_no_lookahead(self):
        a=series();prefix=a[:300];expected=m.compute_features(prefix)
        a[-1]['close']=5000
        actual=m.compute_features(a)
        for d,f in expected.items():self.assertEqual(f,actual[d])
    def test_flat_features(self):
        a=series()
        for r in a:r['close']=100
        f=m.features(a)
        self.assertEqual(f['rsi14'],50)
        self.assertEqual(f['vol20'],0)
        self.assertFalse(f['hot']);self.assertFalse(f['washed'])
    def test_completed_bar_gate(self):
        a=series(350)
        rows=[[r['date'],r['close'],r['close'],r['close'],r['close']] for r in a]
        now=dt.datetime.fromisoformat(a[-1]['date']+'T14:00:00+08:00')
        raw={'data':{'sh000300':{'day':rows}}}
        r=m.fetch('sh000300',now,lambda _:raw)
        self.assertLess(r['history'][-1]['date'],now.date().isoformat())
    def test_bad_prices_rejected(self):
        rows=[[r['date'],r['close'],r['close'],r['close'],r['close']] for r in series()]
        rows[0][2]='NaN'
        with self.assertRaises(ValueError):m.fetch('sh000300',dt.datetime(2026,1,1,tzinfo=m.TZ),lambda _:{'data':{'sh000300':{'day':rows}}})
    def test_duplicate_rejected(self):
        rows=[[r['date'],r['close'],r['close'],r['close'],r['close']] for r in series()]
        rows.append(rows[0])
        with self.assertRaises(ValueError):m.fetch('sh000300',dt.datetime(2026,1,1,tzinfo=m.TZ),lambda _:{'data':{'sh000300':{'day':rows}}})
    def test_future_outcomes_not_filled(self):
        from market_factors import forward
        self.assertIsNone(forward(series(350),349,21))
        self.assertIsNone(forward(series(350),349,63))
    def test_margin_never_uses_future(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'m.json';p.write_text(json.dumps({'margin':{'2026-11-18':20000,'2026-11-20':90000}}))
            self.assertEqual(m.margin_context(p,'2026-11-19')['balance'],20000)
    def test_missing_market_rejected(self):
        with self.assertRaises(ValueError):m.build_market('cn',{},dt.datetime.now(m.TZ))
    def test_failure_preserves_date(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'result.json';p.write_text(json.dumps({'markets':{'cn':{'name':'A股','as_of':'2026-11-18','status':'ok'},'us':{'name':'美股','as_of':'2026-11-18','status':'ok'}}}))
            with patch.object(m,'fetch',side_effect=ValueError('source unavailable')):m.collect(p,dt.datetime(2026,11,20,14,tzinfo=m.TZ))
            r=json.loads(p.read_text());self.assertEqual(r['markets']['cn']['as_of'],'2026-11-18');self.assertEqual(r['markets']['cn']['status'],'stale')
    def test_page_js_parses(self):
        import re
        text=(ROOT/'market-cycle.html').read_text()
        for script in re.findall(r'<script>(.*?)</script>',text,re.S):
            r=subprocess.run(['node','--check','-'],input=script,text=True,capture_output=True)
            self.assertEqual(r.returncode,0,r.stderr)
    def test_score_card_opens_current_market_side_conditions(self):
        text=(ROOT/'market-cycle.html').read_text()
        card=text[text.index('function scoreCard('):text.index('function renderFactors(')]
        details=text[text.index('function openFactorDetails('):text.index('function clearMarket(')]
        js=r'''
const assert=require('assert');let market='cn',opened=null;
const data={cn:{as_of:'2026-12-03',latest:{scores:{top:{score:0},bottom:{score:62.5}}}},us:{as_of:'2026-12-02',latest:{scores:{top:{score:25},bottom:{score:50}}}}};
const DATA={markets:data};let nodes=[{outerHTML:'cn-top-conditions'},{outerHTML:'cn-bottom-conditions'}];
const $=id=>({children:nodes}),openModal=(title,html)=>{opened={title,html}},num=(v,n)=>Number(v).toFixed(n),pct=v=>v+'%';
'''+card+details+r'''
for(const side of ['top','bottom']){const html=scoreCard(data.cn,side);assert(html.includes('data-factor-side="'+side+'"'));assert(html.includes('查看满足条件'));assert(html.includes(num(data.cn.latest.scores[side].score,1)+'%'));}
openFactorDetails('bottom');assert.equal(opened.html,'cn-bottom-conditions');assert(opened.title.includes('2026-12-03'));
market='us';nodes=[{outerHTML:'us-top-conditions'},{outerHTML:'us-bottom-conditions'}];
openFactorDetails('top');assert.equal(opened.html,'us-top-conditions');assert(opened.title.includes('2026-12-02'));
opened=null;openFactorDetails('invalid');assert.equal(opened,null);
'''
        result=subprocess.run(['node','-'],input=js,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("b.onclick=()=>openFactorDetails(b.dataset.factorSide)",text)
        self.assertIn("querySelectorAll('a[href],button,summary')",text)
        self.assertIn("'market-cycle.html':'cycle-index-brief-20261204'",(ROOT/'dashboard.html').read_text())

    def test_index_brief_explains_different_evidence_and_missing_states(self):
        text=(ROOT/'market-cycle.html').read_text()
        self.assertIn('<details id="cycleArchive">',text)
        self.assertIn('旧评分历史不用于验证上面的分指数信号',text)
        start=text.index('const watchGuide=')
        end=text.index('let savedCnArchiveOpen',start)
        js=r'''
const assert=require('node:assert/strict');
const pct=x=>x==null?'—':x+'%',num=x=>String(x);
'''+text[start:end]+r'''
const data={as_of:'2026-12-03',rsi:55.1,ret5:4.1,shared_ic_basis:17.5,min_bias20:{20:-6.4,60:-12.9},rule:{position:true,repair:true,confirmation:true}};
assert.match(watchReading('sh000300',data).why,/IC 贴水 17.5%/);
assert.match(watchReading('sh000300',data).meaning,/约1个月/);
assert.match(watchReading('sh000905',data).meaning,/约3个月/);
assert.match(watchReading('sz399006',data).title,/只有价格信号/);
assert.match(watchReading('sz399006',data).why,/60日线 12.9%/);
assert.match(watchReading('sh000688',data).title,/暂无可靠判断/);
assert.match(watchReading('sh000300',{}).title,/行情缺失/);
for(const [field,value,label] of [['position',false,'未达到'],['repair',false,'还没看到回升'],['confirmation',null,'贴水缺数据'],['confirmation',false,'贴水未达标']]){
 const r=watchReading('sh000300',{...data,rule:{...data.rule,[field]:value}});
 assert.ok(r.title.includes(label));assert.ok(!r.active);
}
'''
        result=subprocess.run(['node','-'],input=js,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_independent_output_workflow(self):
        y=(ROOT/'.github/workflows/market-cycle.yml').read_text()
        self.assertIn('git add -- data/market_cycle.json',y)
        self.assertNotIn('workflow run',y)
        for file in ['live.json','holdings.json','ic_strategy.json']:self.assertNotIn(file,y)
    def test_no_confirmation_api(self):
        self.assertFalse(hasattr(m,'judge'))
        self.assertEqual(m.RULES['version'],'factor-v2')
    def test_page_has_scores_not_confirmation_labels(self):
        text=(ROOT/'market-cycle.html').read_text()
        self.assertIn('因子满足比例',text)
        self.assertIn('年份匹配基准',text)
        self.assertNotIn('顶部风险确认',text)
        self.assertNotIn('趋势修复确认',text)
    def test_navigation(self):
        self.assertIn("'market-cycle.html'",(ROOT/'dashboard.html').read_text())
        self.assertIn("'market-cycle.html':['data/market_cycle.json']",(ROOT/'dashboard-tabs.js').read_text())
        self.assertIn('width:max-content;max-width:100%;height:auto;min-height:44px',(ROOT/'dashboard-shell.css').read_text())

if __name__=='__main__':unittest.main()
