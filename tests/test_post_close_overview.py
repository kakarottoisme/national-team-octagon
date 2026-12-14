"""Member holdings moved, not recalculated; existing sections and refresh stay independent."""
from pathlib import Path
from html.parser import HTMLParser
import json
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = '4639472'


class Ids(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
    def handle_starttag(self, tag, attrs):
        self.ids += [v for k,v in attrs if k == 'id']


class PostCloseTests(unittest.TestCase):
    def test_sections_move_once_and_names_are_consistent(self):
        m = (ROOT/'margin.html').read_text()
        f = (ROOT/'futures-preview.html').read_text()
        self.assertIn('<h1>盘后速览</h1>', m)
        self.assertLess(m.index('id="shareFlows"'), m.index('id="marginSection"'))
        self.assertLess(m.index('id="marginSection"'), m.index('id="memberHoldings"'))
        for level, title in [(2,'中信期货代客 · 上榜持仓'),(3,'选中日持仓概览'),(3,'持仓走势（手）'),(3,'选中日多/空对比（手）')]:
            self.assertEqual(len(re.findall(fr'<h{level}[^>]*>'+re.escape(title)+fr'</h{level}>',m)),1)
            self.assertNotRegex(f,r'<h[23][^>]*>'+re.escape(title)+r'</h[23]>')
        for section,contents in [('shareFlows',('flowKpis','aggChart','oneChart')),('marginSection',('marginIndex','marginDate','marginDayValues','collateralLatest','ch','marginPlot')),('memberHoldings',('memberDate','memberKpis','memberLine','memberBar','memberTable'))]:
            self.assertIn(f'href="#{section}"',m)
            block=m.split(f'<section id="{section}"',1)[1]
            for next_section in ('marginSection','memberHoldings'):
                block=block.split(f'<section id="{next_section}"',1)[0]
            for control in contents:
                self.assertIn(f'id="{control}"',block.split('</main>',1)[0])
        self.assertRegex((ROOT/'dashboard.html').read_text(),r"'margin\.html':'post-close-[a-z0-9-]+'")

        self.assertIn('id="memberTableTitle"',m)
        self.assertNotIn('preview-data/official/futures/',f)
        self.assertNotIn('function refreshHistory(',f)
        self.assertIn('id="icDynamic"',f)
        self.assertRegex(f,r'ic_mo_panel\.js\?v=[A-Za-z0-9_-]+')
        for page in ['index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html']:
            text=(ROOT/page).read_text()
            self.assertNotIn('申赎两融',text)
            self.assertIn('<span>盘后速览</span>',text)
            parser=Ids();parser.feed(text)
            self.assertEqual(len(parser.ids),len(set(parser.ids)),page)

    def test_only_named_layout_uses_dense_scrollable_details(self):
        source=(ROOT/'margin.html').read_text()
        self.assertIn('.post-close #memberDetail .tbx{max-height:var(--member-plot-height);',source)
        self.assertIn('.post-close th,.post-close td{padding:5px 10px;',source)
        self.assertIn('.post-close th{position:sticky;top:0;',source)
        self.assertIn('hint.hidden=el.scrollWidth<=el.clientWidth+1',source)
        self.assertIn('tabindex="0" role="region" aria-labelledby="memberTableTitle"',source)
        self.assertEqual(source.split('id="memberDetail"',1)[1].split('</section>',1)[0].count('<th scope="col">'),8)
        self.assertIn('id="memberCompareRows"',source)
        self.assertNotIn('<colgroup>',source)

    def test_member_cards_share_equal_columns_and_reading_order(self):
        source=(ROOT/'margin.html').read_text()
        grid=source.split('class="post-grid post-member-grid"',1)[1].split('</main>',1)[0]
        order=['memberLineTitle','memberCompareTitle','memberBarTitle','memberTableTitle']
        positions=[grid.index(f'aria-labelledby="{title}"') for title in order]
        self.assertEqual(positions,sorted(positions))
        self.assertIn('.post-close .post-member-grid{grid-template-columns:repeat(2,minmax(0,1fr));align-items:stretch}',source)
        self.assertIn('.post-close .post-member-grid .post-chart{height:var(--member-plot-height);',source)
        self.assertEqual(source.count('grid:{top:32,left:64,right:34,bottom:30}'),2)

    def test_member_range_comparison_uses_chart_window_and_handles_missing_values(self):
        source=(ROOT/'margin.html').read_text()
        block=source[source.index('function memberRangePoints('):source.index('function renderLine(')]
        js=r"""
const assert=require('node:assert/strict');
const els={memberCompareDate:{},memberCompareRows:{}};
const $=id=>els[id],uiEsc=String,fmt0=v=>v==null?'—':v.toLocaleString('zh-CN');
SOURCE
const dates=['2026-11-03','2026-11-04','2026-11-05','2026-11-06','2026-11-09'];
const im=[38000,41000,41000,28000,30000];
const html=()=>els.memberCompareRows.innerHTML;
const cell=(change,date)=>new RegExp('>'+change+'</span><time[^>]*>'+date+'</time>');
renderCompare(['IM'],dates,[im]);
assert.match(els.memberCompareDate.textContent,/2026-11-09/);
assert.match(html(),cell('-8,000','2026-11-03'));
assert.match(html(),cell('-11,000','2026-11-04'));
assert.match(html(),cell('\\+2,000','2026-11-06'));
assert.doesNotMatch(html(),/2026-11-05/);
renderCompare(['IM'],dates.slice(-2),[im.slice(-2)]);
assert.match(html(),cell('0','2026-11-09'));
assert.doesNotMatch(html(),/2026-11-04/);
renderCompare(['IC','IM'],dates.slice(0,3),[[0,null,-100],[null,123,null]]);
assert.match(els.memberCompareDate.textContent,/2026-11-05/);
assert.match(html(),cell('-100','2026-11-03'));
assert.match(html(),cell('—','2026-11-03'));
assert.match(html(),cell('—','2026-11-04'));
assert.match(html(),cell('0','2026-11-05'));
renderCompare(['IM'],[dates[0]],[[0]]);
assert.equal((html().match(/>0<\/span>/g)||[]).length,3);
renderCompare([],[],[]);
assert.match(html(),/暂无区间数据/);
""".replace('SOURCE',block)
        result=subprocess.run(['node','-'],input=js,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('renderLine(products,dates,selInWindow,seriesData);\n renderCompare(products,dates,seriesData);',source)

    def test_member_trend_tooltip_follows_vertical_order_without_reordering_series(self):
        source=(ROOT/'margin.html').read_text()
        trend=source.split('function renderLine(',1)[1].split('let chartBar=',1)[0]
        self.assertRegex(trend,r"tooltip:\{trigger:'axis',order:'valueDesc',")
        self.assertIn('series:products.map((p,i)=>({',trend)
        self.assertIn('data:seriesData[i]',trend)
        self.assertIn('data:products}',trend)

    def test_member_trend_selected_day_uses_centered_dot(self):
        source=(ROOT/'margin.html').read_text()
        trend=source.split('function renderLine(',1)[1].split('let chartBar=',1)[0]
        marker=trend.split('markPoint:',1)[1].split('triggerLineEvent:',1)[0]
        self.assertIn('coord:[selDate,getVal(getRec(p,selDate))]',marker)
        self.assertIn("symbol:'circle',symbolSize:5",marker)
        self.assertNotIn('symbolOffset',marker)

    def test_refresh_and_state_are_isolated(self):
        m=(ROOT/'margin.html').read_text()
        self.assertIn('Promise.all([refreshMargin(),window.etfFlows.refresh(),collateralRead])',m)
        self.assertIn('new IntersectionObserver',m)
        self.assertIn('setInterval(refreshCombinedIfVisible,refreshInterval)',m)
        self.assertIn('if(pending)return pending',m)
        self.assertIn('member_product:selProduct,member_window:selWindow,member_metric:selMetric,member_date:selDate',m)
        self.assertIn('memberHoldings.setDate(this.value)',m)
        self.assertIn('id="memberLineFoot"',m)
        self.assertIn("setInterval(()=>autoRefresh('timer'),60000)",(ROOT/'futures-preview.html').read_text())

    def test_migrated_real_records_match_original_renderer(self):
        original=subprocess.check_output(['git','show',BASE+':futures-preview.html'],cwd=ROOT,text=True)
        old=original[original.index('const PRODUCTS='):original.index('/* ===== Futures automatic refresh:')]
        current=(ROOT/'margin.html').read_text()
        new=current[current.index('function renderIfChanged('):current.index('let marginData=')] + current[current.index('/* Moved member-history display;'):current.index('</script><script>\nlet combinedPending')]
        packs={}
        for p in ['IH','IF','IC','IM']:
            data=json.loads((ROOT/'preview-data/official/futures'/f'{p}.json').read_text())
            dates=sorted(data['records'])[-3:]
            packs[p]={'schema_version':data['schema_version'],'records':{d:data['records'][d] for d in dates}}
        stub="""
const assert=require('assert');const source=PACKS;
function context(){
 const els={},options={},buttons=[];
 const element=id=>els[id]||(els[id]={textContent:'',innerHTML:'',value:'',disabled:false});
 const host={querySelectorAll(){return buttons}};
 const document={getElementById(id){return id==='memberHoldings'?host:element(id)},querySelectorAll(){return buttons}};
 const location={search:'',href:'https://example.test/margin.html'},history={replaceState(_,__,u){location.href=String(u)}};
 const window={top:{},futuresBusy:false},uiNumber=v=>v==null||v===''||!Number.isFinite(+v)?null:+v,uiEsc=v=>String(v??'');
 const echarts=window.echarts={init(el){return {off(){},on(){},resize(){},clear(){},setOption(o){options[Object.keys(els).find(k=>els[k]===el)]=o}}}};
 const addEventListener=()=>{},pageNotice=()=>{},syncPressed=()=>{};
 const readJSON=async url=>source[url.match(/futures\\/(\\w+)\\.json/)[1]];
 return {els,options,document,$:element,location,history,window,uiNumber,uiEsc,echarts,addEventListener,pageNotice,syncPressed,readJSON};
}
async function run(code,moved){
 const c=context();const args=Object.keys(c),values=Object.values(c);
 const tail=moved?`await window.memberHoldings.refresh();window.memberHoldings.setProduct('IC');window.memberHoldings.setDate('HISTDATE');`:`await refreshHistory();setProduct('IC');setDate('HISTDATE');`;
 await new Function(...args,'return (async()=>{'+code+'\\n'+tail+'})()')(...values);
 const prefix=moved?'member':'';
 return {kpis:c.els[moved?'memberKpis':'kpis'].innerHTML,rows:c.els[moved?'memberTable':'tb'].innerHTML,
 date:c.els[moved?'memberDate':'dateSel'].value,
 line:c.options[moved?'memberLine':'chLine'].series.map(s=>s.data),
 bar:c.options[moved?'memberBar':'chBar'].series.map(s=>s.data)};
}
(async()=>assert.deepEqual(await run(NEW,true),await run(OLD,false)))().catch(e=>{console.error(e);process.exit(1)});
"""
        hist=sorted(packs['IC']['records'])[0]
        js=stub.replace('PACKS',json.dumps(packs,ensure_ascii=False)).replace('HISTDATE',hist)
        js=js.replace('NEW',json.dumps(new,ensure_ascii=False)).replace('OLD',json.dumps(old,ensure_ascii=False))
        result=subprocess.run(['node','-'],input=js,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_original_financial_sections_and_strategy_file_preserved(self):
        current=(ROOT/'margin.html').read_text()
        baseline=subprocess.check_output(['git','show','05b19b4:margin.html'],cwd=ROOT,text=True)
        # Keep shared time windows and the independent ETF implementation unchanged.
        for start,end in [('function observationWindow(','\n}'),('const ETF_BENCHMARKS=','</script>')]:
            a=current.index(start);b=baseline.index(start)
            self.assertEqual(current[a:current.index(end,a)],baseline[b:baseline.index(end,b)])
        old=subprocess.check_output(['git','show','05b19b4:ic_mo_panel.js'],cwd=ROOT)
        self.assertEqual((ROOT/'ic_mo_panel.js').read_bytes(),old)

    def test_all_affected_javascript_parses(self):
        for page in ['index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html','dashboard.html']:
            for code in re.findall(r'<script>(.*?)</script>',(ROOT/page).read_text(),re.S):
                result=subprocess.run(['node','--check','-'],input=code,text=True,capture_output=True)
                self.assertEqual(result.returncode,0,page+result.stderr)
        result=subprocess.run(['node','--check',str(ROOT/'dashboard-tabs.js')],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':
    unittest.main()
