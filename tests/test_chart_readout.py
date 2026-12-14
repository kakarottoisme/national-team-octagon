"""Compact floating tooltip and real index quote display regression."""
from pathlib import Path
import subprocess
import unittest
ROOT=Path(__file__).resolve().parents[1]

class PointReadoutTests(unittest.TestCase):
    def test_compact_floating_display_not_bottom(self):
        source=(ROOT/'index.html').read_text()
        self.assertNotIn('point-readout',source)
        self.assertIn("triggerOn:'mousemove|click'",source)
        fields=source[source.index('const tooltip=compactHover(charts[i]'):source.index('charts[i].setOption',source.index('const tooltip=compactHover(charts[i]'))]
        for name in ('MACD','DIF','DEA'): self.assertNotIn("name:'"+name+"'",fields)
        self.assertIn("indexPointField(i,m,t,n)",fields)
        self.assertIn("name:'主ETF价格'",fields)

    def test_formatter_single_time_missing_date_and_outside_position(self):
        source=(ROOT/'index.html').read_text()
        code=source[source.index('const INDEX_CODES='):source.index('/* End compact floating readout. */')]
        fake="""
const assert=require('assert');const uiNumber=v=>v==null||v===''||!Number.isFinite(+v)?null:+v;const uiEsc=v=>String(v).replace(/</g,'&lt;');
let LIVE={date:'20261118',index_minutes:{sh000688:{date:'20261118',t:['0930','0932'],p:[1234.56,1235]}}},view='live';
const document={documentElement:{clientWidth:1000}},innerWidth=1000,innerHeight=800;
let actions=[];const plot={dataset:{},getBoundingClientRect(){return {left:100,right:400,top:200,bottom:440,width:300}},setAttribute(){}};
const chart={getDom(){return plot},convertToPixel(){return 80},dispatchAction(a){actions.push(a)}};
"""
        checks="""
assert.deepStrictEqual(matchedIndexValues(6,{date:'20261118'},['09:30','09:31']),[1234.56,null]);
assert.deepStrictEqual(matchedIndexValues(6,{date:'20261117'},['09:30']),[null]);
view='2026-11-04';const hist={date:'2026-11-04',index_minutes:{sh000905:{date:'2026-11-04',interval_minutes:5,t:['1325','1330'],p:[6384.644,6385]}}};
assert.deepStrictEqual(matchedIndexValues(3,hist,['13:25','13:26']),[6384.644,null]);
const backfill=indexPointField(3,hist,['13:25','13:26'],'中证500');assert.equal(backfill.name,'中证500指数 · 5分钟');assert.equal(backfill.format(backfill.data[0]),'6384.64 点');assert.equal(backfill.format(backfill.data[1]),'无5分钟点');
const missing=indexPointField(3,{date:'2026-11-04'},['13:25'],'中证500');assert.equal(missing.format(null),'当日未存档');
assert.deepStrictEqual(matchedIndexValues(3,{...hist,date:'2026-11-03'},['13:25']),[null]);view='live';
const fields=[{name:'指数',data:[1234.56,1235],format:v=>pointNumber(v,2,' 点')},{name:'ETF价格',data:[1.305,0],format:v=>pointNumber(v,3)}];
const opt=compactHover(chart,['09:30','09:31'],fields);let html=opt.formatter([{dataIndex:0},{dataIndex:0}]);assert.equal(html.split('09:30').length,2);assert(html.includes('1234.56 点'));assert(!html.includes('MACD'));
assert.equal(pointNumber(null,2),'—');assert.equal(pointNumber(0,2),'0.00');
let pos=hoverPosition(plot,[20,100],{contentSize:[180,140]});assert.equal(pos[0],32);assert.equal(pos[1],30); // 12px beside pointer, inside chart
pos=hoverPosition(plot,[280,100],{contentSize:[180,140]});assert.equal(pos[0],88); // flip left while staying inside
const narrow={getBoundingClientRect(){return {left:21,right:369,top:220,bottom:464,width:348}}};document.documentElement.clientWidth=390;pos=hoverPosition(narrow,[170,165],{contentSize:[180,140]});assert.equal(pos[0],182); // right of line, narrowed rather than centered above it
const small={getBoundingClientRect(){return {left:400,right:620,top:220,bottom:464,width:220}}};document.documentElement.clientWidth=1000;pos=hoverPosition(small,[160,100],{contentSize:[180,200]});assert.equal(pos[0],172); // only overflow when no in-chart side fits
const edge={getBoundingClientRect(){return {left:770,right:990,top:550,bottom:790,width:220}}};pos=hoverPosition(edge,[210,220],{contentSize:[240,260]});assert.equal(pos[0],-42);assert(pos[1]+550>=8);assert(pos[1]+550+260<=792);
const classes=new Set(),dom={style:{},classList:{remove(k){classes.delete(k)},toggle(k,v){if(v)classes.add(k);else classes.delete(k)}},getBoundingClientRect(){return {width:Math.min(288,parseFloat(this.style.maxWidth)||288),height:classes.has('chart-hover-narrow')?235:140}}};
document.documentElement.clientWidth=390;
for(const x of [0,30,100,170,240,330,347]){
 pos=hoverPosition(narrow,[x,100],{contentSize:[288,140]},dom);const width=dom.getBoundingClientRect().width;
 assert(pos[0]>=x+12-0.01||pos[0]+width<=x-12+0.01,'tooltip crossed pointer at '+x);
 assert(pos[0]+21>=8-0.01);assert(pos[0]+21+width<=382+0.01);assert(pos[1]+220>=8);assert(pos[1]+220+dom.getBoundingClientRect().height<=792);
}
// ECharts snaps the line to a category: position must use that line, not raw mouse x.
document.documentElement.clientWidth=1000;
pos=opt.position([30,100],[{dataIndex:0}],null,null,{contentSize:[180,140]});assert.equal(pos[0],92);
// Moving to a roomy card restores normal width and horizontal rows.
pos=hoverPosition(plot,[20,100],{contentSize:[288,140]},dom);assert(!classes.has('chart-hover-narrow'));assert.equal(dom.getBoundingClientRect().width,288);
plot.onkeydown({key:'Home',preventDefault(){}});assert.equal(actions.at(-1).dataIndex,0);plot.onkeydown({key:'ArrowRight',preventDefault(){}});assert.equal(actions.at(-1).dataIndex,1);
assert.equal(opt.appendToBody,true);
const window={visualViewport:{width:390,height:690,offsetTop:0}};
for(const id of ['marketIntradayChart','marketDailyChart']){
 const local={...plot,id,getBoundingClientRect(){return {left:21,top:540,width:348,height:247}}};
 const market=compactHover({...chart,getDom:()=>local,convertToPixel:()=>250},['13:40'],fields);
 assert.equal(market.appendToBody,false);
 const sz={contentSize:[185,92]};
 const [x,y]=market.position([264,135],[{dataIndex:0}],null,null,sz);
 assert(x>=8&&x+185<=250-12);assert(y>=8&&y+92+540<=682);
 local.getBoundingClientRect=()=>({left:21,top:-105,width:348,height:247});
 const [x2,y2]=market.position([264,136],[{dataIndex:0}],null,null,sz);
 assert.equal(x2,x);assert(y2-105>=8&&y2+92<=239);
}
"""
        result=subprocess.run(['node','-e',fake+code+checks],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_each_axis_follows_own_data_without_other_card_extremes(self):
        source=(ROOT/'index.html').read_text()
        code=source.split('/* ===== Shared ETF percentage axis: prices never enter this scale ===== */',1)[1].split('/* ===== End shared ETF percentage axis ===== */',1)[0]
        fake="const assert=require('assert');const uiNumber=v=>v==null||v===''||!Number.isFinite(+v)?null:+v;"
        checks="""
const small={pre:100,p:[99.8,99.9,100.1]},large={pre:1,p:[.96,1.03]};
const before=JSON.stringify([small,large]),a=etfPctAxis(small),b=etfPctAxis(large);
assert(a.min<-.2&&a.max>.1);assert(a.max-a.min<1);assert(b.min<-4&&b.max>3);assert.notDeepEqual(a,b);assert.equal(JSON.stringify([small,large]),before);
assert.deepStrictEqual(etfPctAxis({pre:6000,p:[6060,5880]}),etfPctAxis({pre:6,p:[6.06,5.88]}));
const positive=etfPctAxis({pre:100,p:[101,101.2]});assert(positive.min>0);assert(positive.max>1.2);
const flat=etfPctAxis({pre:1,p:[1,1]});assert(flat.min<0&&flat.max>0);assert(flat.max-flat.min<=.2);
const none=etfPctAxis({});assert(none.min<none.max);assert(Number.isFinite(none.interval));
assert.deepStrictEqual(etfPercentSeries({pre:1,p:[null,'',NaN,Infinity,0,-1]}),[null,null,null,null,null,null]);
const quiet=adaptiveValueAxis([.03,.08,0],.01,true);assert.equal(quiet.min,0);assert(quiet.max>=.08&&quiet.max<1);
const amount=adaptiveValueAxis([0,2,6],.01,true);assert.equal(amount.min,0);assert(amount.max>6);
const negative=adaptiveValueAxis([-8,-7.9]);assert(negative.min<-8&&negative.max>-7.9);assert(negative.max<0);
"""
        result=subprocess.run(['node','-'],input=fake+code+checks,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotIn('sharedPctAxis(ms,TODAY)',source)
        self.assertIn('pctAxis=etfPctAxis(m)',source)
        self.assertIn('data:t,min:0,max:t.length-1',source)
        self.assertIn('amountAxis=adaptiveValueAxis(a,0.01,true)',source)
        self.assertIn('pctAxis.min<=0&&pctAxis.max>=0',source)
        self.assertNotIn('{name:"价格",type:"line",data:p',source)

    def test_real_index_date_parser_and_optional_failure(self):
        import sys;sys.path.insert(0,str(ROOT))
        from index_quotes import parse_index_minutes,fetch_index_minutes
        payload={'data':{'sh000688':{'data':{'date':'20261118','data':['0930 1234.56 1 2','0931 1235.00 1 2']}}}}
        self.assertEqual(parse_index_minutes(payload,'sh000688','20261118')['p'],[1234.56,1235.0])
        with self.assertRaises(ValueError):parse_index_minutes(payload,'sh000688','20261117')
        self.assertEqual(fetch_index_minutes('20261118',fetch=lambda url:(_ for _ in ()).throw(OSError('offline'))),{})

if __name__=='__main__':unittest.main()
