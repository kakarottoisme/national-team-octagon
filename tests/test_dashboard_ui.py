"""Front-end contract tests. Run: python3 -m unittest discover -s tests -p test_dashboard_ui.py

These tests do not fetch market data or modify runtime state. They guard the
four published pages against visual/interaction drift and accidental formula changes.
"""
from pathlib import Path
import re
import subprocess
import unittest
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("index.html", "margin.html", "futures-preview.html", "risk-preview.html")


class Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.dialogs = []
        self.icons = []
        self.scripts = []
        self.current_script = None
        self.details = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if a.get("role") == "dialog":
            self.dialogs.append(a)
        if tag == "link" and a.get("rel") in ("icon", "apple-touch-icon"):
            self.icons.append(a)
        if tag == "details":
            self.details += 1
        if tag == "script" and "src" not in a:
            self.current_script = []

    def handle_data(self, text):
        if self.current_script is not None:
            self.current_script.append(text)

    def handle_endtag(self, tag):
        if tag == "script" and self.current_script is not None:
            self.scripts.append("".join(self.current_script))
            self.current_script = None


class DashboardContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = {name: (ROOT / name).read_text(encoding="utf-8") for name in PAGES}
        cls.parsed = {}
        for name, text in cls.sources.items():
            p = Collector()
            p.feed(text)
            cls.parsed[name] = p

    def test_common_style_is_identical(self):
        styles = [(ROOT / "dashboard-base.css").read_text() for text in self.sources.values() if 'href="dashboard-base.css?v=cleanup-20261202"' in text]
        self.assertEqual(len(styles),len(self.sources))
        self.assertEqual(len(set(styles)), 1)
        self.assertIn("min-height:44px", styles[0])
        self.assertIn("repeat(4,minmax(0,1fr))", styles[0])
        self.assertNotIn("auto-fit", styles[0])

    def test_brand_and_favicons_are_shared(self):
        self.assertEqual(len({repr(p.icons) for p in self.parsed.values()}), 1)
        expected_titles={"index.html":"资金观察","margin.html":"申赎两融","futures-preview.html":"期指持仓","risk-preview.html":"全球风险"}
        for name,text in self.sources.items():
            self.assertIn('src="logo-mark.png?v=lk-1" width="38" height="38" alt="捞金自由看板"', text)
            self.assertIn(f'<title>捞金自由看板 · {expected_titles[name]}</title>',text)
            self.assertIn('data-ui-version="3"', text)
            self.assertNotIn('rel="icon" type="image/png" sizes="64x64" href="data:', text)

    def test_no_duplicate_ids_or_accordion(self):
        for name, p in self.parsed.items():
            with self.subTest(page=name):
                self.assertEqual(len(p.ids), len(set(p.ids)))
                self.assertEqual(p.details, 0 if name != "futures-preview.html" else 0)
                self.assertGreater(len(p.dialogs), 0)
                for d in p.dialogs:
                    self.assertEqual(d.get("aria-modal"), "true")
                    self.assertIn(d["aria-labelledby"], p.ids)

    def test_dialog_and_navigation_behavior_shared(self):
        blocks = []
        for text in self.sources.values():
            blocks.append(re.search(r"/\* ===== Unified dashboard dialogs.*?/\* ===== End unified dashboard UI behavior ===== \*/", text, re.S).group())
            self.assertIn("if(event.key==='Escape')", text)
            self.assertIn("el.inert=true", text)
            self.assertIn("state.focus.focus()", text)
            for target in PAGES:
                self.assertIn('href="' + target + '"', text)
        self.assertEqual(len(set(blocks)), 1)

    def test_futures_bc_rules_use_matching_chinese_actions(self):
        text = self.sources["futures-preview.html"]
        self.assertIn('&gt;MA250×1.01 加 2 手<br>&lt;MA250×0.99 减 2 手', text)
        self.assertIn('≥10% 加 2 手<br>&lt;3% 减 2 手<br>3% ≤ 贴水 <10% 不加不减', text)
        self.assertNotIn('C = +2 手', text)
        self.assertNotIn('C = −2 手', text)
        self.assertIn('低于 MA250×0.99 减 2 手（撤出趋势加仓）', text)
        self.assertIn('不低于 10% 加 2 手，低于 3% 减 2 手，介于其间不加不减', text)

    def test_funds_indicator_dom_order(self):
        t = self.sources["index.html"]
        kpis = re.search(r'<div class="kpis">(.*?)\n</div>', t, re.S).group(1)
        labels = re.findall(r'<div class="lb">(.*?)</div>', kpis)
        self.assertEqual(labels, ["大额分钟成交额", "主动净买入（推算）", "同时点倍数", "已归档天数"])
        explanation='买方主动接受卖方报价-卖方主动接受买方报价'
        self.assertIn('id="kCf">'+explanation,t)
        self.assertIn('kCf.textContent="'+explanation+'";',t)
        self.assertIn("kCf.textContent=hist.net==null?'':'"+explanation+"';",t)
        entry=(ROOT/'dashboard.html').read_text()
        self.assertIn("'index.html':'archive-loading-20261202'",entry)

    def test_data_paths_and_financial_formulas_preserved(self):
        funds = self.sources["index.html"]
        for token in ['"./data/live.json?t="', '"./data/history.json?t="', "'./data/minutes/'", "preview-data/turnover-baseline.json", "alignedTotal/dens.reduce((a,b)=>a+b,0)", "amt/den", "v=>v>1", "setInterval(()=>{if(view==='live'&&!document.hidden)refresh()},60000)"]:
            self.assertIn(token, funds)
        futures = self.sources["futures-preview.html"]
        for token in ["preview-data/official/futures/", "data/ic_strategy.json?t=", "rec.net_short", "rec.long_observed", "rec.short_observed", "connectNulls:false"]:
            self.assertIn(token, futures)
        self.assertIn("data/margin_balance.json?", self.sources["margin.html"])
        risk = self.sources["risk-preview.html"]
        self.assertIn("preview-data/global.json?t=", risk)
        self.assertIn("m.status==='connected'||m.status==='connected_stale'", risk)
        self.assertIn("m.status==='restricted'?'受限不转录':'未接入，不能据此判断风险'", risk)

    def test_header_master_is_one_stylesheet(self):
        css = (ROOT / "dashboard-shell.css").read_text(encoding="utf-8")
        self.assertIn("--shell-head-h:120px", css)
        self.assertIn("--shell-head-h:68px", css)
        self.assertIn("--shell-icon:38px", css)
        self.assertIn("--shell-title-size:18px", css)
        self.assertIn("--shell-title-lh:26px", css)
        self.assertIn("text-overflow:ellipsis", css)
        crumb = re.search(r"header\.top \.crumb\{[^}]+\}", css).group()
        self.assertNotIn("ellipsis", crumb)
        self.assertNotIn("nowrap", crumb)
        expected = {
            "index.html": "宽基 ETF · 盘中活跃度与主动买卖方向",
            "margin.html": "ETF 申赎 · 沪深两融 · 日度数据",
            "futures-preview.html": "中信期货(代客) · CFFEX 前20会员",
            "risk-preview.html": "利率条件与融资成本 · 读最新值与历史",
            "etf-flows.html": "宽基 ETF · 全市场申赎，非国家队专属",
        }
        for name, text in self.sources.items():
            with self.subTest(page=name):
                self.assertIn('href="dashboard-shell.css"', text)
                tail = text.split('href="dashboard-base.css?v=cleanup-20261202"', 1)[1]
                self.assertNotIn(".ui-page .top .shell-head{", tail)
                self.assertNotIn(".ui-page .crumb{font-size:13px}", tail)
                header = re.search(r"<header\b[^>]*>(.*?)</header>", text, re.S).group(1)
                self.assertIn("<h1>", header)
                self.assertIn('title="' + expected[name] + '"', header)
                self.assertIn(">" + expected[name] + "<", header)
        self.assertNotIn("不评级不构成建议", self.sources["risk-preview.html"])
        self.assertNotIn("这是用户自己的回测规则，不是投资建议，也不保证将来重复。", self.sources["futures-preview.html"])
        self.assertNotIn("schema 2.0-safe：", self.sources["risk-preview.html"])
        self.assertIn('grid-template-areas:"title actions" "meta actions"', css)
        self.assertIn("--type-sec-title:16px", css)
        self.assertIn("--type-sec-meta:13px", css)
        self.assertIn("--type-ctrl-h:36px", css)

    def test_calendar_compact_legend_in_summary(self):
        source = self.sources['index.html']
        self.assertNotIn('涨跌幅见格内', source)
        self.assertIn('.calendar-card{padding:12px;gap:6px;align-self:start}', source)
        self.assertIn('slots=Math.ceil((offset+count)/7)*7', source)
        self.assertNotIn('for(let i=0;i<42;i++)', source)
        calendar = source.split('function renderCalendar(cur,follow=false){',1)[1].split('function table(cur)',1)[0]
        self.assertIn("document.getElementById('calendarSummary').innerHTML=", calendar)
        self.assertIn("+'<div class=\"calendar-scale\"", calendar)
        self.assertIn('成交额热度：浅色少、深色多', calendar)
        self.assertNotIn('.ui-page .lg{font-size:14px;min-height:48px}', source)
        self.assertIn('.ui-page .lg{font-size:14px;line-height:22px;min-height:0;padding:0 12px 6px;align-content:start}', source)
        self.assertIn('#g>.c:not(.sum):not(.calendar-card){align-self:start}', source)

    def test_funds_calendar_selects_shared_date_and_preserves_history(self):
        source = self.sources['index.html']
        self.assertIn('id="calendarDays"', source)
        self.assertIn('#g>.c.sum{grid-column:1/-1}', source)
        self.assertLess(source.index('class="c calendar-card"'), source.index('E.concat('))
        self.assertNotIn('id="tb"', source)
        self.assertNotIn('<h2>日度汇总</h2>', source)
        code = source.split('/* ===== Calendar selection: shared date state, no fabricated missing days ===== */',1)[1].split('/* ===== End calendar selection ===== */',1)[0]
        stub = r'''
const assert=require('assert');
const elements={},create=()=>({dataset:{},attrs:{},style:{setProperty(k,v){this[k]=v}},setAttribute(k,v){this.attrs[k]=v},getAttribute(k){return this.attrs[k]},children:[],set innerHTML(v){this.html=v;this.children=[]},get innerHTML(){return this.html||''},appendChild(b){this.children.push(b)},insertAdjacentHTML(_,v){this.children.push({html:v})}});
const document={getElementById:id=>elements[id]||(elements[id]=create()),createElement:create};
const uiEsc=String,uiNumber=v=>v==null||v===''||!Number.isFinite(+v)?null:+v,pointNumber=(v,n,u='')=>uiNumber(v)==null?'—':(+v).toFixed(n)+u;
let H={'2025-11-14':{'总成交额':999},'2026-11-02':{'合计':0,'总成交额':0,'上证收盘':3500,'上证涨跌幅':0},'2026-11-30':{'合计':200,'总成交额':200,'上证收盘':3600,'上证涨跌幅':1},'2026-12-02':{'合计':100,'总成交额':100,'上证收盘':3700,'上证涨跌幅':-1},'2026-12-03':{'合计':null}};
const ARCHIVED=new Set(['2026-11-02','2026-11-30']),archiveStatus={phase:'ready'};const archiveCandidateDates=[];
const TODAY='2026-12-02',sel={value:'live'},onSel=()=>selected=sel.value,kpi=()=>{},marketState=()=> '交易中';let selected=null;
'''
        checks = r'''
const before=JSON.stringify(H);table(TODAY);assert.equal(calendarMonth,'2026-12');assert.equal(elements.calendarSelected.textContent,TODAY);assert(elements.calendarSummary.innerHTML.includes('现值'));assert(elements.calendarSummary.innerHTML.includes('100.00 亿'));
let chosen=elements.calendarDays.children.find(b=>b.dataset?.date===TODAY);assert.equal(chosen.attrs['aria-pressed'],'true');chosen.onclick();assert.equal(selected,'live');
moveCalendarMonth(-1);assert.equal(calendarMonth,'2026-11');assert.equal(elements.calendarDays.children.filter(b=>b.dataset&&!b.disabled).length,2);chosen=elements.calendarDays.children.find(b=>b.dataset?.date==='2026-11-30');chosen.onclick();assert.equal(selected,'2026-11-30');table(selected);assert(elements.calendarSummary.innerHTML.includes('200.00 亿'));assert(elements.calendarSummary.innerHTML.includes('上证收盘'));assert.equal(calendarMonth,'2026-11');
chooseCalendarDate('2025-11-14');assert.equal(selected,'2026-11-30');assert.deepEqual(fundsDates(),['2026-11-02','2026-11-30',TODAY]);
chooseCalendarDate('2026-11-29');assert.equal(selected,'2026-11-30');table(TODAY);assert.equal(calendarMonth,'2026-12');assert.equal(elements.calendarDays.children.find(b=>b.dataset?.date==='2026-12-01').disabled,true);
assert.equal(heatColor(null,200),'#f5f6f8');assert.notEqual(heatColor(0,200),heatColor(100,200));assert(elements.calendarMonth.innerHTML.includes('2026-11'));assert.equal(JSON.stringify(H),before);console.log('date linkage, month navigation, null/zero, live and history preserved');
'''
        result = subprocess.run(['node','-'],input=stub+code+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_multi_day_chart_is_independent_of_selected_date(self):
        source=self.sources['index.html']
        self.assertIn('<h2>分时走势</h2>',source)
        self.assertNotIn('<h2>今日分时走势</h2>',source)
        code=source.split('let sumRenderKey=null;',1)[1].split('/* 概览指标：',1)[0]
        stub=r'''
const assert=require('assert'),title={innerHTML:''},document={getElementById:()=>title};
let view='live',TODAY='2026-12-02',sel={value:'live'},calls=0,option,click;
const E=[['测试ETF','code']],COL=['#334155'],V={axis:'#aaa',grid:'#eee',sse:'#345'};
const uiNumber=v=>v==null?null:+v,compactHover=()=>({}),pointNumber=String,onSel=()=>{};
const charts=Array(8);charts[7]={setOption:o=>{calls++;option=o},off:()=>{},on:(_,f)=>click=f};
const H={'2025-11-14':{'各组成交额':{'测试ETF':999},'总成交额':999},'2026-12-01':{'各组成交额':{'测试ETF':10},'总成交额':10,'上证收盘':3600},'2026-12-02':{'各组成交额':{'测试ETF':20},'总成交额':20,'上证收盘':3700},'2026-12-03':{'各组成交额':{'测试ETF':30},'总成交额':30,'上证收盘':3800}};
const ARCHIVED=new Set(['2026-12-01','2026-12-02']);
let sumRenderKey=null;
'''
        checks=r'''
const original=JSON.stringify(H);drawSum();assert.equal(calls,1);assert(title.innerHTML.includes('多日资金走势图'));assert(!title.innerHTML.includes('class="es"'));assert(!title.innerHTML.includes('2026-12-02'));assert.deepEqual(option.series[0].data,[10,20]);
view='2026-12-01';sel.value=view;drawSum();assert.equal(calls,1);assert.deepEqual(option.xAxis[1].data,[...ARCHIVED].sort());assert.equal(JSON.stringify(H),original);
assert.equal(option.xAxis[0].data.length,ARCHIVED.size);assert.deepEqual(option.series[1].data,[3600,3700]);
H['2025-11-14']['各组成交额']['测试ETF']=1000;drawSum();assert.equal(calls,1);
H['2026-12-02']['各组成交额']['测试ETF']=25;drawSum();assert.equal(calls,2);assert.deepEqual(option.series[0].data,[10,25]);
ARCHIVED.add('2026-12-03');drawSum();assert.equal(calls,3);assert.deepEqual(option.xAxis[1].data,[...ARCHIVED].sort());assert.deepEqual(option.series[0].data,[10,25,30]);
'''
        result=subprocess.run(['node','-'],input=stub+code+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_funds_archive_count_and_compact_ratio_use_actual_packets(self):
        source=self.sources['index.html']
        validation=source.split('function completeMinuteArchive(',1)[1].split('let refreshQueued=',1)[0]
        kpi_code=source.split('function kpi(',1)[1].split('/* ===== Calendar selection:',1)[0]
        stub=r'''
const assert=require('assert'),fs=require('fs');
const E=[["上证50","sh510050",["sh510050"]],["沪深300","sh510300",["sh510300","sh510310","sh510330","sz159919"]],["中证A500","sz159352",["sz159352","sh563220","sz159353"]],["中证500","sh510500",["sh510500","sz159922","sh512500","sh510580"]],["中证1000","sh512100",["sh512100","sz159845","sh560010","sz159629"]],["创业板","sz159915",["sz159915","sz159952","sz159949","sz159977"]],["科创50","sh588000",["sh588000","sh588080"]]];
const uiNumber=v=>v==null||v===''||!Number.isFinite(+v)?null:+v;
const elements={},document={getElementById:id=>elements[id]||(elements[id]={innerHTML:'',textContent:''})};
const ARCHIVED=new Set(),archiveStatus={phase:'loading'};let archiveCandidateDates=[];let H={},TODAY='2026-12-02',view='live',LIVE=null,BASE=null,HIST_MINUTES=null;
const pageNotice=()=>{},drawSum=()=>{},fillSel=()=>{},table=()=>{},sameTime=()=>({den:10,prog:50});
let hist={net:null,ratio:2,total:140,den:70};const historicalKpi=()=>hist;
const data=JSON.parse(fs.readFileSync('data/history.json'));const before=JSON.stringify(data);
async function j(url){const path=url.replace(/^\.\//,'').split('?')[0];return path==='data/history.json'?data:JSON.parse(fs.readFileSync(path))}
'''
        checks=r'''
(async()=>{
 await loadHist();await new Promise(resolve=>setTimeout(resolve,25));const expected=fs.readdirSync('data/minutes').filter(f=>f.endsWith('.json')).filter(f=>completeMinuteArchive(JSON.parse(fs.readFileSync('data/minutes/'+f)),f.slice(0,10))).map(f=>f.slice(0,10)).sort();
 assert.deepEqual([...ARCHIVED].sort(),expected);assert(expected.length>0);assert(expected.length<Object.keys(H).length);
 const good=JSON.parse(fs.readFileSync('data/minutes/'+expected[0]+'.json'));assert(completeMinuteArchive(good,expected[0]));
 const bad=structuredClone(good);delete bad.etfs.sh510050;assert(!completeMinuteArchive(bad,expected[0]));assert(!completeMinuteArchive(good,'2099-01-01'));
 bad.etfs=structuredClone(good.etfs);bad.etfs.sh510050.a[0]=null;assert(!completeMinuteArchive(bad,expected[0]));
 LIVE={etfs:Object.fromEntries(E.map(e=>[e[1],{amt:20,t:['1430'],a:[20]}]))};kpi(TODAY);
 assert.equal(elements.k4.innerHTML,expected.length+'<small>天</small>');assert(elements.k4f.textContent.startsWith(expected[0]));
 assert.equal(elements.kBf.textContent,'140.0 亿 ÷ 20 日同时点基准 70.0 亿');assert.equal(elements.kB.innerHTML,'2.00<small>×</small>');
 view=expected[0];kpi(view);assert.equal(elements.kBf.textContent,'140.0 亿 ÷ 20 日同时点基准 70.0 亿');
 hist={net:null,ratio:null,total:null,den:null};kpi(view);assert.equal(elements.kB.innerHTML,'—');assert.equal(elements.kBf.textContent,'');
 assert.equal(JSON.stringify(data),before);console.log(JSON.stringify({archive_days:expected.length,first:expected[0],daily_rows:Object.keys(H).length}));
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        result=subprocess.run(['node','-'],input=stub+'function completeMinuteArchive('+validation+'function kpi('+kpi_code+checks,text=True,capture_output=True,cwd=ROOT)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_design_audit_scope_and_display_states(self):
        funds=self.sources['index.html']
        self.assertIn("fundsDates().reverse().filter(d=>d!=TODAY)",funds)
        self.assertIn("h=dates.includes(date)?H[date]:null",funds)
        self.assertIn("5分钟存档 · 不计算1分钟大额",funds)
        self.assertIn("5分钟数据 · 不计算1分钟大额",funds)
        self.assertIn("E[i][2].length+' 只合计'",funds)
        self.assertIn("成交额（亿元） · 上证指数（点）",funds)
        for name in ['futures-preview.html','ic_mo_panel.js']:
            src=(ROOT/name).read_text()
            if name=='futures-preview.html':src+=(ROOT/'ic_mo_panel.js').read_text()
            self.assertIn('→ 每档 1 手，最多4手',src)
            self.assertNotIn('→ 加1手，最多4手',src)
        risk=self.sources['risk-preview.html']
        self.assertIn("部分指标未更新 · 保留最后有效数据",risk)
        self.assertIn("未更新源 ",risk)
        self.assertIn('grid-template-columns:minmax(0,1fr);gap:4px',risk)
        self.assertIn('收盘价与均线（点） · 因子满足比例（%）',(ROOT/'market-cycle.html').read_text())

    def test_cycle_navigation_has_all_shared_icons(self):
        cycle = (ROOT / 'market-cycle.html').read_text(encoding='utf-8')
        nav = re.search(r'<nav class="view-tabs"[^>]*>(.*?)</nav>', cycle, re.S).group(1)
        links = re.findall(r'<a\b[^>]*>(.*?)</a>', nav, re.S)
        self.assertEqual(len(links), 5)
        for link in links:
            self.assertEqual(link.count('<svg '), 1)
            self.assertIn('<span>', link)
        original_nav = re.search(r'<nav class="view-tabs"[^>]*>(.*?)</nav>', self.sources['risk-preview.html'], re.S).group(1)
        self.assertEqual(re.findall(r'<svg .*?</svg>', nav, re.S)[:4], re.findall(r'<svg .*?</svg>', original_nav, re.S))
        cycle_icon = re.findall(r'<svg .*?</svg>', nav, re.S)[4]
        runtime = (ROOT / 'dashboard-tabs.js').read_text(encoding='utf-8')
        self.assertIn(cycle_icon, runtime)
        self.assertIn('stroke-linejoin="round"', cycle_icon)
        for name in (*PAGES, 'market-cycle.html'):
            self.assertRegex((ROOT / name).read_text(encoding='utf-8'), r'dashboard-tabs\.js\?v=[A-Za-z0-9_-]+')
        css = (ROOT / 'dashboard-shell.css').read_text(encoding='utf-8')
        self.assertIn('.ui-page .view-tab{gap:6px}', css)
        self.assertIn('.ui-page .view-tab svg{display:none;width:16px;height:16px;flex:none}', css)

    def test_futures_refresh_follows_latest_and_retains_history(self):
        source = self.sources['futures-preview.html']
        code = source.split('function nextObservationDate(', 1)[1].split('async function refreshHistory()', 1)[0]
        stub = "const assert=require('assert');function nextObservationDate(" + code
        checks = r'''
const dates=['2026-11-18','2026-11-19','2026-11-20'];
assert.equal(nextObservationDate(null,null,dates),'2026-11-20');
assert.equal(nextObservationDate('2026-11-19','2026-11-19',dates),'2026-11-20');
assert.equal(nextObservationDate('2026-11-18','2026-11-19',dates),'2026-11-18');
assert.equal(nextObservationDate('2026-11-18',null,dates),'2026-11-18');
assert.equal(nextObservationDate('2099-01-01',null,dates),'2026-11-20');
assert.equal(nextObservationDate(null,null,[]),null);
'''
        result = subprocess.run(['node','-'],input=stub+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('selDate=nextObservationDate(selDate,previousLatest,sortedAll)',source)
        self.assertIn("get('signal'),sel.dataset.latest,dates)",source)
        self.assertIn('sel.dataset.latest=latest.date',source)

    def test_dashboard_preserves_explicit_release_version(self):
        source = (ROOT / 'dashboard.html').read_text(encoding='utf-8')
        self.assertIn("'futures-preview.html':'execution-chain-20261202'", source)
        self.assertIn("url.searchParams.set('v',requestedVersion===version?version:pageRevisions[name]||version)", source)
        code = source.split('const requestedVersion=',1)[1].split('function mount(',1)[0]
        for search, expected in [('?v=ic20-release','ic20-release'),('','tooltip-side-20261123'),('?v=bad%2Fpath','tooltip-side-20261123')]:
            stub = "const assert=require('assert');const location={search:" + repr(search) + "};const requestedVersion=" + code + "assert.equal(version," + repr(expected) + ");"
            result = subprocess.run(['node','-'],input=stub,text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
        parsed = Collector()
        parsed.feed(source)
        for script in parsed.scripts:
            result = subprocess.run(['node','--check','-'],input=script,text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_futures_timer_visibility_and_busy_gates(self):
        source=self.sources['futures-preview.html']
        code=source.split('/* ===== Futures automatic refresh: active view only, no reload ===== */',1)[1].split('/* ===== End futures automatic refresh ===== */',1)[0]
        stub=r'''
const assert=require('assert');const events={},docEvents={};let tick=null,interval=0,now=2000,calls=0;
const top={},parent={};const window={top,parent,futuresBusy:false,reloadIC(){},refresh(){calls++;return Promise.resolve()}};
const location={origin:'https://example.test'};const document={hidden:false,addEventListener(k,f){docEvents[k]=f}};
const Date={now(){return now}};const addEventListener=(k,f)=>{events[k]=f};
const setInterval=(f,ms)=>{tick=f;interval=ms};const pageNotice=()=>{};
'''
        checks=r'''
assert.equal(interval,60000);tick();assert.equal(calls,0);
events.message({source:{},origin:location.origin,data:{kind:'view-visibility',page:'futures-preview.html',visible:true}});assert.equal(calls,0);
events.message({source:parent,origin:location.origin,data:{kind:'view-visibility',page:'futures-preview.html',visible:true}});assert.equal(calls,1);
now+=60000;tick();assert.equal(calls,2);assert.equal(window.futuresRefreshStats.lastReason,'timer');
window.futuresBusy=true;now+=60000;tick();assert.equal(calls,2);window.futuresBusy=false;
document.hidden=true;now+=60000;tick();assert.equal(calls,2);
document.hidden=false;docEvents.visibilitychange();assert.equal(calls,3);
events.message({source:parent,origin:location.origin,data:{kind:'view-visibility',page:'futures-preview.html',visible:false}});now+=60000;tick();assert.equal(calls,3);
events.message({source:parent,origin:location.origin,data:{kind:'view-visibility',page:'futures-preview.html',visible:true}});assert.equal(calls,4);
'''
        result=subprocess.run(['node','-'],input=stub+code+checks,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        dashboard=(ROOT/'dashboard.html').read_text()
        self.assertIn("kind:'view-visibility'",dashboard)
        self.assertIn('signalVisibility(previous,false)',dashboard)
        self.assertIn('signalVisibility(next,true)',dashboard)
        self.assertIn("addEventListener('visibilitychange'",dashboard)
        self.assertIn('active===name',dashboard)

    def test_inline_javascript_parses(self):
        for name, p in self.parsed.items():
            for i, script in enumerate(p.scripts):
                with self.subTest(page=name, script=i):
                    result = subprocess.run(["node", "--check", "-"], input=script, text=True, capture_output=True, check=False)
                    self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
