"""All saved dates use the current card; keep native 1m/5m facts unchanged."""
import json
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


def node(script):
    result = subprocess.run(['node', '-'], input=script, text=True,
                            capture_output=True, cwd=ROOT)
    if result.returncode:
        raise AssertionError(result.stderr)
    return result.stdout.strip()


class HistoricalCardStyle(unittest.TestCase):
    def test_all_saved_dates_through_real_renderer(self):
        source = (ROOT / 'index.html').read_text()
        groups = source.split('const E=', 1)[1].split(';', 1)[0]
        funcs = source[source.index('function coverageRatio('):source.index('async function sseRows(')]
        validation = source[source.index('function completeMinuteArchive('):source.index('let historyInFlight=')]
        script = r'''
const assert=require('assert'),fs=require('fs');
const uiNumber=v=>v==null||v===''||!Number.isFinite(+v)?null:+v;
const elements={},document={getElementById:id=>elements[id]||(elements[id]={innerHTML:'',textContent:'',style:{}})};
const V={axis:'#999',grid:'#eee',base:'#ddd',line:'#334155',zero:'#ccc',barHi:'#3d6a9e',barLo:'#e3e6eb',thr:'#999',macP:'#ccc',macN:'#ddd',dif:'#888',dea:'#ccc'};
let rendered;const charts=Array.from({length:7},()=>({setOption:o=>rendered=o,clear:()=>{}}));
const compactHover=(_,times,fields)=>({times,fields}),indexPointField=()=>({}),pointNumber=String;
const ema=(a,n)=>{const k=2/(n+1),o=[];a.forEach((v,i)=>o.push(i?v*k+o[i-1]*(1-k):v));return o};
let view='history';let HIST_TURNOVER=JSON.parse(fs.readFileSync('preview-data/turnover-history.json'));
const history=JSON.parse(fs.readFileSync('data/history.json')),index=JSON.parse(fs.readFileSync('data/archive-index.json'));
const E=''' + groups + ';\n' + funcs + '\n' + validation + r'''
let files=0,valid=0,draws=0,five=0,one=0;
for(const file of fs.readdirSync('data/minutes').filter(f=>f.endsWith('.json'))){
 files++;const date=file.slice(0,10),doc=JSON.parse(fs.readFileSync('data/minutes/'+file));
 if(!completeMinuteArchive(doc,date))continue;
 valid++;view=date;const before=JSON.stringify(doc),h=history[date];
 for(let i=0;i<E.length;i++){
  const [name,code]=E[i],original=doc.etfs[code],m={...original,date,index_minutes:doc.index_minutes,total_amt_yi:h['各组成交额'][name]};
  const result=drawEtf(i,m,h[name]),title=elements['t'+i].innerHTML,interval=m.interval_minutes||1;
  assert.deepEqual(rendered.series[0].data,etfPercentSeries(original));
  assert.deepEqual(rendered.series[1].data.map(x=>x.value),original.a);
  assert.equal(rendered.xAxis[0].data.length,original.t.length);
  assert.equal(rendered.series.length,2);assert.equal(rendered.tooltip.fields[1].name,'主ETF价格');
  assert(title.includes('class="nm"'));assert(title.includes('class="pc"'));assert(title.includes('class="es"'));assert(!title.includes('class="m1"'));
  assert(!title.includes('同时点'));assert(!title.includes('只合计'));assert(!title.includes('class="cd"'));
  const tm=historicalSameTime(code,m),rows=HIST_TURNOVER.codes[code].days;
  const prior=rows.filter(r=>r[0]<date).slice(-20),current=rows.find(r=>r[0]===date)?.[1];
  if(prior.length===20&&current!=null){assert(tm);assert(Math.abs(tm.x-current/(prior.reduce((s,r)=>s+r[1],0)/20))<1e-12);assert(!title.includes(tm.x.toFixed(2)+'×'))}
  if(interval===5){
   five++;assert.equal(result,null);assert(title.includes('>成交额<'));assert(title.includes(h['各组成交额'][name].toFixed(2)));
   assert(title.includes('5分钟存档'));assert(!title.includes('>大额<'));assert(!title.includes('· 占比 '));
   assert(rendered.series[1].data.every(x=>x.itemStyle.color===V.barLo));assert.deepEqual(rendered.series[1].markLine.data,[]);
  }else{one++;assert.equal(result,h[name]);assert(title.includes('>大额<'));assert(title.includes(h[name].toFixed(2)));assert(title.includes('· 占比 '))}
  draws++;
 }
 assert.equal(JSON.stringify(doc),before);
}
assert.equal(valid,index.count);assert(valid>0&&one>0&&five>0);
view='live';const m=JSON.parse(fs.readFileSync('data/live.json')).etfs[E[0][1]];
const sameTime=()=>({x:1.23});drawEtf(0,m,0);assert(elements.t0.innerHTML.includes('>大额<'));assert(elements.t0.innerHTML.includes('0.00'));assert(!elements.t0.innerHTML.includes('1.23×'));
console.log(JSON.stringify({files,valid,draws,five,one,live:1}));
'''
        report = json.loads(node(script))
        self.assertEqual(report['draws'], report['valid'] * 7)
        self.assertEqual(report['files'], len(list((ROOT / 'data/minutes').glob('*.json'))))

    def test_missing_values_and_insufficient_baseline_not_zero(self):
        source = (ROOT / 'index.html').read_text()
        funcs = source[source.index('function historicalSameTime('):source.index('/* ===== Shared ETF percentage axis:')]
        script = r'''
const assert=require('assert'),uiNumber=v=>v==null||v===''||!Number.isFinite(+v)?null:+v;
const E=[['ETF','code',['code']]];let HIST_TURNOVER={codes:{code:{members:['code'],days:[]}}};
''' + funcs + r'''
const empty=head('ETF',null,null,null,null,null,5,null);assert(empty.includes('>—<'));assert(empty.includes('5分钟存档'));assert(!empty.includes('同时点'));assert(!empty.includes('0.00'));
const zero=head('ETF',0,0,0,{ratio:0},null,1);assert(zero.includes('0.00'));assert(zero.includes('0%'));
const packet={date:'2026-11-30',t:['1500']};assert.equal(historicalSameTime('code',packet),null);
for(let i=1;i<=20;i++)HIST_TURNOVER.codes.code.days.push(['2026-11-'+String(i).padStart(2,'0'),10]);
HIST_TURNOVER.codes.code.days.push(['2026-11-30',20],['2026-12-01',99999]);
assert.equal(historicalSameTime('code',packet).x,2);assert.equal(historicalSameTime('code',{...packet,t:['1455']}),null);
HIST_TURNOVER.codes.code.members=['wrong'];assert.equal(historicalSameTime('code',packet),null);
HIST_TURNOVER.codes.code.members=['code'];HIST_TURNOVER.codes.code.days[0][1]=null;assert.equal(historicalSameTime('code',packet),null);
'''
        node(script)

    def test_shared_geometry_and_no_date_cutoff(self):
        source = (ROOT / 'index.html').read_text()
        self.assertIn('grid-template-rows:22px auto;min-height:0', source)
        self.assertIn("historicalSameTime(code,m)", source)
        self.assertIn("total_amt_yi:h['各组成交额']?.[e[0]]", source)
        self.assertNotIn("view<'2026-12-02'", source)
        self.assertIn('height:var(--national-card-height,286px)', source)
        self.assertIn("'index.html':'history-card-unified-20261203'", (ROOT/'dashboard.html').read_text())
        for body in re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>',source,re.S):
            if body.strip():
                result = subprocess.run(['node','--check'],input=body,text=True,capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr)


if __name__ == '__main__':
    unittest.main()
