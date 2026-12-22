import copy,datetime as dt,json,re,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import market_turnover as m
import live_runner as runner
ROOT=Path(__file__).resolve().parents[1]
NOW=dt.datetime(2026,12,3,15,3,tzinfo=m.TZ)

def quote(times=m.TIMES,date='20261203',amount='100000000'):
 return 'quotebridge_v6_time_bk_883957_today('+json.dumps({m.KEY:{'name':m.NAME,'date':date,'data':';'.join(t+',100,'+amount+',1,1' for t in times)}})+')'
def daily():
 return 'quotebridge_v6_line_bk_883957_01_last('+json.dumps({'name':m.NAME,'data':'20261202,1,1,1,1,1,24100000000;20261203,1,1,1,1,1,24100000000'})+')'

class Turnover(unittest.TestCase):
 def test_amount_is_per_minute_not_volume_or_cumulative(self):
  row=m.parse_time(quote(),NOW,m.parse_daily(daily(),NOW))
  self.assertTrue(row['complete']);self.assertEqual(row['amount_yi'],241)
  self.assertEqual(row['five_t'][0],'0930');self.assertEqual(row['five_cumulative_yi'][1],6)
  self.assertNotIn('1300',row['t']);self.assertFalse(row['interpolated'])
 def test_bad_number_gap_wrong_day_and_identity_rejected(self):
  for raw in [quote(amount='-1'),quote(amount='NaN'),quote(date='20261202'),quote(times=m.TIMES[1:]),quote().replace(json.dumps(m.NAME),json.dumps('other')),quote().replace(m.KEY,'bk_899050')]:
   with self.assertRaises(ValueError):m.parse_time(raw,NOW,{})
 def test_closed_day_sum_mismatch_rejected(self):
  with self.assertRaises(ValueError):m.parse_time(quote(),NOW,{'2026-12-03':{'amount_yi':200}})
 def test_stale_intraday_and_future_day_rejected(self):
  with self.assertRaises(ValueError):m.parse_time(quote(times=m.TIMES[:5]),NOW.replace(hour=10,minute=0),{})
  rows=m.parse_daily(daily(),NOW.replace(hour=14));self.assertNotIn('2026-12-03',rows)
 def test_native_history_callback_no_name_but_exact_code(self):
  raw='quotebridge_v6_line_bk_883957_61_2026('+json.dumps({'data':';'.join('20261202'+t+',1,1,1,1,1,100000000' for t in m.TIMES)})+')'
  rows=m.parse_minute_history(raw,NOW,m.parse_daily(daily(),NOW),m.MINUTE_URL.format(year=2026));self.assertEqual(rows['2026-12-02']['amount_yi'],241)
  with self.assertRaises(ValueError):m.parse_minute_history(raw.replace('883957','899050'),NOW,{},'url')
 def test_source_failure_preserves_snapshot_and_no_fake_update(self):
  old=m.empty();old['daily']=m.parse_daily(daily(),NOW);old['minutes']['2026-12-03']=m.parse_time(quote(),NOW,old['daily']);old['latest']='2026-12-03'
  out,errors=m.collect(old,NOW,fetch=lambda u:(_ for _ in ()).throw(ValueError('failed')))
  self.assertEqual(out,old);self.assertTrue(errors)
 def test_complete_snapshot_not_replaced_with_partial(self):
  old=m.empty();old['daily']=m.parse_daily(daily(),NOW);old['minutes']['2026-12-03']=m.parse_time(quote(),NOW,old['daily']);old['latest']='2026-12-03'
  out,errors=m.collect(old,NOW.replace(hour=10,minute=0),fetch=lambda u:daily() if u==m.DAILY_URL else quote(times=m.TIMES[:31]))
  self.assertEqual(out['minutes'],old['minutes'])
 def test_published_real_data_independent_recomputation(self):
  from decimal import Decimal
  doc=m.read_existing();m.validate(doc);self.assertEqual(doc['code'],'883957');self.assertIn('2026-12-02',doc['minutes']);self.assertIn('2026-12-03',doc['minutes'])
  for day,row in doc['minutes'].items():
   total=sum(map(lambda x:Decimal(str(x)),row['a']))
   self.assertLess(abs(total-Decimal(str(row['amount_yi']))),Decimal('.00001'))
   if day in doc['daily']:self.assertLessEqual(abs(total-Decimal(str(doc['daily'][day]['amount_yi']))),Decimal('.05'))
   else:self.assertEqual(m.integrity_state(doc,day),'pending_daily' if row['complete'] else 'intraday_partial')
 def test_market_failure_does_not_block_etf_and_scoped_single_writer(self):
  from tests.test_live_runner import payload,at
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'data').mkdir();old=payload();old['etfs']['sh510050']['p'][-1]=1
   (root/'data/live.json').write_text(json.dumps(old));(root/'data/market_turnover.json').write_text(json.dumps(m.empty()))
   with patch.object(runner,'ROOT',root),patch.object(runner,'sync_main'),patch.object(runner,'git') as git,patch('futures_pages_sync.main',return_value=0):
    result=runner.publish_once(clock=lambda:at(10,0),collect=payload,market_collect=lambda:(_ for _ in ()).throw(ValueError('market failed')))
    self.assertIn('published',result);self.assertEqual(git.call_args_list[0].args,('add','--','data/live.json'))
 def test_etf_failure_does_not_block_valid_market(self):
  from tests.test_live_runner import payload,at
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'data').mkdir();(root/'data/live.json').write_text(json.dumps(payload()));(root/'data/market_turnover.json').write_text(json.dumps(m.empty()))
   market=m.empty();market['daily']={'2026-11-18':{'amount_yi':1,'source_url':'url'}}
   with patch.object(runner,'ROOT',root),patch.object(runner,'sync_main'),patch.object(runner,'git') as git,patch('futures_pages_sync.main',return_value=0):
    runner.publish_once(clock=lambda:at(10,0),collect=lambda:(_ for _ in ()).throw(ValueError('ETF failed')),market_collect=lambda:market)
    self.assertEqual(git.call_args_list[0].args,('add','--','data/market_turnover.json'))
    self.assertEqual(json.loads((root/'data/live.json').read_text()),payload())
 def test_pages_failure_after_push_never_repushes(self):
  from tests.test_live_runner import payload,at
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'data').mkdir();(root/'data/live.json').write_text(json.dumps(payload()));(root/'data/market_turnover.json').write_text(json.dumps(m.empty()))
   market=m.empty();market['daily']={'2026-11-18':{'amount_yi':1,'source_url':'url'}}
   with patch.object(runner,'ROOT',root),patch.object(runner,'sync_main'),patch.object(runner,'git') as git,patch('futures_pages_sync.main',side_effect=ValueError('not served')):
    with self.assertRaises(runner.PublishError):runner.publish_once(clock=lambda:at(10,0),collect=payload,market_collect=lambda:market)
    self.assertEqual(sum(call.args[0]=='push' for call in git.call_args_list),1)
 def test_frontend_exact_twenty_days_and_real_missing(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('function marketIntegrity('):s.index('function drawMarket(')]
  js="const assert=require('assert');let view='live';const uiNumber=v=>v==null?null:+v;let MARKET={latest:'2026-12-03',daily:{},minutes:{}};"
  js+="for(let i=0;i<21;i++){let d=new Date(Date.UTC(2026,10,i+10)).toISOString().slice(0,10);MARKET.daily[d]={amount_yi:100};MARKET.minutes[d]={complete:true,amount_yi:100,five_t:['1000'],five_cumulative_yi:[100]}};MARKET.minutes['2026-12-03']={five_t:['1000'],five_cumulative_yi:[110]};MARKET.daily['2026-12-03']={amount_yi:110};"
  js+=code+"assert.equal(marketSelection().ratio,1.1);delete MARKET.minutes[Object.keys(MARKET.daily).sort().slice(-21)[0]];assert.equal(marketSelection().ratio,null);view='2026-12-01';assert.equal(marketSelection('2026-12-01').row,undefined);"
  r=subprocess.run(['node','-'],input=js,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stderr)
  self.assertIn('loadMarket()',s);self.assertIn('connectNulls:false',s);self.assertIn(".slice(-30)",s)

 def test_chart_follows_selection_and_latest_mode_advances(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('function marketIntegrity('):s.index('let refreshQueued=')]
  js=r'''const assert=require('assert');let view='2026-11-25',marketRenderKey=null,marketLoadFailed=false,option,calls=0;
const uiNumber=v=>v==null?null:+v,pointNumber=String,compactHover=(chart,labels,fields)=>({labels,fields}),V={base:'#ddd',grid:'#eee'};
const elements={},document={getElementById:id=>elements[id]||(elements[id]={})};
const make=v=>({complete:true,five_t:['0930','0935'],five_cumulative_yi:[v,v*2],amount_yi:v*2,t:['0930','0935']});
let MARKET={latest:'2026-12-03',daily:{'2026-11-23':{amount_yi:16},'2026-11-24':{amount_yi:18},'2026-11-25':{amount_yi:20},'2026-12-02':{amount_yi:240},'2026-12-03':{amount_yi:200}},minutes:{'2026-11-23':make(8),'2026-11-24':make(9),'2026-11-25':make(10),'2026-12-02':make(120),'2026-12-03':make(100)}};
const marketCharts=[{setOption:o=>{option=o;calls++}},null];
'''+code+r'''
const original=JSON.stringify(MARKET);drawMarket(view);
assert.equal(marketSelection(view).day,'2026-11-25');assert.equal(elements.marketAmount.innerHTML,'20.00<small>亿</small>');
assert.equal(elements.marketPriorMissing.hidden,true);
assert.deepEqual(option.series.map(s=>s.name),['2026-11-25','2026-11-24']);
assert.deepEqual(option.series[0].data,[10,20]);assert.deepEqual(option.series[1].data,[9,18]);
assert.deepEqual(option.tooltip.fields.map(s=>s.name),['2026-11-25','2026-11-24']);
assert.equal(JSON.stringify(MARKET),original);drawMarket(view);assert.equal(calls,1);
view='2026-11-24';drawMarket(view);assert.deepEqual(option.series.map(s=>s.name),['2026-11-24','2026-11-23']);assert.equal(calls,2);
MARKET.latest='2026-12-04';MARKET.daily['2026-12-04']={amount_yi:220};MARKET.minutes['2026-12-04']=make(110);drawMarket(view);
assert.equal(view,'2026-11-24');assert.deepEqual(option.series.map(s=>s.name),['2026-11-24','2026-11-23']);assert.equal(calls,3);
view='live';drawMarket(view);assert.deepEqual(option.series.map(s=>s.name),['2026-12-04','2026-12-03']);
assert.equal(elements.marketPriorMissing.hidden,true);assert.deepEqual(option.series[0].data,[110,220]);
MARKET.latest='2026-12-07';MARKET.daily['2026-12-07']={amount_yi:260};MARKET.minutes['2026-12-07']=make(130);drawMarket(view);
assert.deepEqual(option.series.map(s=>s.name),['2026-12-07','2026-12-04']);
view='2026-11-25';delete MARKET.minutes['2026-11-24'];drawMarket(view);
assert.equal(elements.marketPriorMissing.hidden,false);assert.equal(option.series[1].name,'2026-11-24');assert.deepEqual(option.series[1].data,[null,null]);
delete MARKET.minutes['2026-11-25'];drawMarket(view);assert.equal(elements.marketIntradayChart.hidden,true);assert.equal(elements.marketIntradayEmpty.hidden,false);
assert.equal(marketSelection(view).day,'2026-11-25');assert.equal(option.series[0].name,'2026-11-25');
'''
  r=subprocess.run(['node','-'],input=js,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stderr)
  self.assertIn("if(view===day&&epoch===refreshEpoch)drawMarket(day)",s)
  self.assertIn('<h3 id="marketIntradayTitle">今昨累计成交额对比</h3>',s)
  self.assertNotIn('同时刻对比',s[s.index('<section class="c" aria-labelledby="marketIntradayTitle"'):s.index('id="marketIntradayChart"')])
  self.assertRegex((ROOT/'dashboard.html').read_text(),r"'index\.html':'[a-z0-9-]+'",'index requires its own cache revision')

 def test_intraday_total_uses_prior_twenty_complete_days_at_exact_quote_time(self):
  s=(ROOT/'index.html').read_text();code=s[s.index('function marketIntegrity('):s.index('let refreshQueued=')]
  fixtures=json.dumps(m.TIMES)
  js=r'''const assert=require('assert');let view='live',marketRenderKey=null,marketLoadFailed=false;
const uiNumber=v=>v==null?null:+v,elements={},document={getElementById:id=>elements[id]||(elements[id]={})},marketCharts=[null,null];
const times='''+fixtures+r''',day='2026-12-07',prior='2026-12-04',row={t:['1356'],amount_yi:12000,complete:false};
const history=Array.from({length:20},(_,i)=>'2026-11-'+String(i+1).padStart(2,'0'));
const archive=(share,{total=20000,complete=true}={})=>({t:times,complete,amount_yi:total,cumulative_yi:times.map(t=>t==='1356'?total*share:t==='1355'?total*.5:t==='1500'?total:total*.4)});
const MARKET={latest:day,minutes:{[day]:row,'2026-09-30':archive(.2),'2026-12-02':archive(.9,{complete:false}),'2026-12-03':archive(.9,{total:123}), '2026-12-08':archive(.95)},daily:{[prior]:{amount_yi:20400.903},'2026-09-30':{amount_yi:20000},'2026-12-03':{amount_yi:20000},'2026-12-08':{amount_yi:20000}}};
for(const [i,date] of history.entries()){MARKET.minutes[date]=archive(i<10?.7:.9);MARKET.daily[date]={amount_yi:20000};}
'''+code+r'''
assert.deepEqual(['0930','1000','1130','1230','1300','1330','1500','1599'].map(marketElapsedMinutes),[0,30,120,null,120,150,240,null]);
const progress=t=>marketHistoricalProgress(day,t,MARKET.minutes,MARKET.daily);
assert.equal(progress('1356'),.8);assert.equal(progress('1355'),.5);
assert.equal(progress('0930'),null);assert.equal(progress('1230'),null);assert.equal(progress('1500'),null);
assert.deepEqual(['0944','1000','1130','1301','1315','1316','1500'].map(marketTurnoverAnchor),[null,'0945','1115','1116','1130','1301',null]);
const pulseMarket={minutes:{},daily:{}};
for(const d of history){
 pulseMarket.minutes[d]={t:times,complete:true,amount_yi:20000,cumulative_yi:times.map(t=>t==='1500'?20000:t==='1400'||t==='1130'?10000:8000)};
 pulseMarket.daily[d]={amount_yi:20000};
}
const forecast=(tick,anchor,earlier)=>marketEstimateTurnover({t:[anchor,tick],cumulative_yi:[earlier,12000],amount_yi:12000,complete:false},day,pulseMarket);
assert.equal(forecast('1400','1345',9600),24000);
assert.equal(forecast('1400','1345',6000),25500); // fast, cap to +12.5% of remainder
assert.equal(forecast('1400','1345',11880),22500); // slow, cap to -12.5% of remainder
assert.equal(forecast('1130','1115',9600),23000); // AM average of 12,000 and 10,000 remaining
assert.equal(forecast('1400','1344',6000),24000); // missing anchor uses no pace correction
const pm=(d,end,mid,at,complete=false)=>({date:d,t:complete?times:['1130',end],complete,amount_yi:complete?20000:at,cumulative_yi:(complete?times:['1130',end]).map(t=>t==='1130'?mid:t===end?at:t==='1500'?20000:null)});
for(const d of history)pulseMarket.minutes[d]=pm(d,'1330',9000,11000,true);
for(const d of [day,'2026-12-08']){
 pulseMarket.minutes[d]=pm(d,'1330',9000,12000,true);pulseMarket.daily[d]={amount_yi:20000};
}
assert.equal(marketAfternoonComparison(pm(day,'1330',9000,12000),day,pulseMarket),50);
assert.equal(marketAfternoonComparison(pm(day,'1330',9000,10000),day,pulseMarket),-50);
assert.equal(marketAfternoonComparison(pm(day,'1330',9000,11000),day,pulseMarket),0);
assert.equal(marketAfternoonComparison(pm(day,'1329',9000,12000),day,pulseMarket),null);
assert.equal(marketAfternoonComparison(pm(prior,'1330',9000,12000),day,pulseMarket),null);
const held=pulseMarket.minutes[history[0]];delete pulseMarket.minutes[history[0]];
assert.equal(marketAfternoonComparison(pm(day,'1330',9000,12000),day,pulseMarket),null);
pulseMarket.minutes[history[0]]=held;
assert.equal(marketTurnoverTotals({complete:false,t:['1500'],amount_yi:17000},null,null,null,day,MARKET).actual,null);
assert.equal(marketTurnoverTotals(null,null,{complete:false,t:['1459'],amount_yi:17000}).priorTotal,null);
assert.equal(marketTurnoverTotals(null,null,{complete:true,t:['1500'],amount_yi:17500}).priorTotal,17500);
DRAW();
assert.equal(elements.marketPriorTotalLabel.textContent,'昨日总成交额');
assert.equal(elements.marketPriorTotal.textContent,'20,400.90 亿');
assert.equal(elements.marketTodayTotalLabel.textContent,'预计今日总成交额');
assert.equal(elements.marketTodayTotal.textContent,'15,000.00 亿');
assert.equal(elements.marketPriorMissing.hidden,false);
delete MARKET.minutes['2026-09-30'];
const deleted=MARKET.minutes[history[0]];delete MARKET.minutes[history[0]];
DRAW();assert.equal(elements.marketTodayTotal.textContent,'—');
MARKET.minutes[history[0]]=deleted;
drawMarket(day,day,true);assert.equal(elements.marketTodayTotalLabel.textContent,'累计至 13:56 · 待收盘数据');assert.equal(elements.marketTodayTotal.textContent,'12,000.00 亿');
drawMarket(day,'2026-12-08');assert.equal(elements.marketTodayTotal.textContent,'12,000.00 亿');
MARKET.daily[day]={amount_yi:19000};DRAW();
assert.equal(elements.marketTodayTotalLabel.textContent,'今日总成交额');
assert.equal(elements.marketTodayTotal.textContent,'19,000.00 亿');
view=day;DRAW();
assert.equal(elements.marketPriorTotalLabel.textContent,'上一交易日总成交额');
assert.equal(elements.marketTodayTotalLabel.textContent,'当日总成交额');
assert.equal(elements.marketTodayTotal.textContent,'19,000.00 亿');
function DRAW(){drawMarket(day,day,false)}
'''
  r=subprocess.run(['node','-'],input=js,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stderr)

 def test_daily_average_uses_exactly_the_displayed_closed_bars(self):
  source=(ROOT/'index.html').read_text()
  code=source[source.index('function pointNumber('):source.index('function matchedIndexSource(')]+source[source.index('function marketIntegrity('):source.index('let refreshQueued=')]
  js=r'''const assert=require('assert');let view='live',marketRenderKey=null,marketLoadFailed=false,option;
const uiNumber=v=>v==null?null:+v,compactHover=(chart,labels,fields)=>({fields}),V={base:'#ddd',grid:'#eee'};
const elements={},document={getElementById:id=>elements[id]||(elements[id]={})};
const marketCharts=[null,{setOption:o=>option=o}];
const days=Array.from({length:31},(_,i)=>'2026-01-'+String(i+1).padStart(2,'0'));
const MARKET={latest:'2026-02-02',minutes:{'2026-02-02':{amount_yi:9999}},daily:Object.fromEntries(days.map((d,i)=>[d,{amount_yi:16000+i}]))};
'''+code+r'''
drawMarket();const bar=option.series[0];
assert.deepEqual(bar.data,Array.from({length:30},(_,i)=>16001+i));
assert.equal(bar.markLine.data[0].yAxis,16015.5);assert.equal(bar.markLine.lineStyle.type,'dashed');
assert.equal(bar.markLine.label.show,false);
assert.equal(elements.marketDailyLegend.hidden,false);assert.equal(option.grid.top,42);
assert.equal(elements.marketDailyAverage.hidden,false);assert.equal(elements.marketDailyAverageValue.textContent,'16015.50 亿');
assert.equal(elements.marketDailyAverageValue.textContent,option.tooltip.fields[0].format(bar.markLine.data[0].yAxis));
MARKET.daily[days[12]].amount_yi=null;drawMarket();assert.equal(option.series[0].markLine,undefined);
assert.equal(elements.marketDailyAverage.hidden,true);assert.equal(elements.marketDailyAverageValue.textContent,'');
MARKET.daily[days[12]].amount_yi=16012;delete MARKET.daily[days[0]];delete MARKET.daily[days[1]];
drawMarket();assert.equal(option.series[0].data.length,29);assert.equal(option.series[0].markLine,undefined);assert.equal(elements.marketDailyAverage.hidden,true);
'''
  r=subprocess.run(['node','-'],input=js,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stderr)

 def test_market_cards_share_single_heading_without_blank_alignment_row(self):
  source=(ROOT/'index.html').read_text()
  head=source[source.index('<section class="c" aria-labelledby="marketDailyTitle"'):source.index('id="marketDailyChart"')]
  self.assertLess(head.index('<h3 id="marketDailyTitle">近30日成交额</h3>'),head.index('id="marketDailyLegend"'))
  self.assertIn('class="market-bar-key"><span>当日成交额</span>',head)
  self.assertLess(head.index('当日成交额'),head.index('30日均额'))
  self.assertNotIn('<p',head)
  self.assertNotIn('每日一根柱',head)
  self.assertIn('id="marketPriorMissing" hidden',source)
  self.assertIn('.market-ch{height:283px;min-width:0;margin:0 4px 8px}',source)
  self.assertIn('@media(max-width:699px){.ui-page[data-ui-view="funds"] .market-ch{height:247px}}',source)
  self.assertIn('gap:16px;align-items:start',source)

if __name__=='__main__':unittest.main()
