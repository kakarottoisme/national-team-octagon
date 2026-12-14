"""Execute the real margin date-selection code; no finance-data mutation."""
from pathlib import Path
import json, subprocess, unittest
ROOT=Path(__file__).resolve().parents[1]
SOURCE=(ROOT/'margin.html').read_text()
DRAW=SOURCE[SOURCE.index('function drawMargin(){'):SOURCE.index('async function refreshMargin(){')]
RENDER=SOURCE[SOURCE.index('function renderIfChanged('):SOURCE.index('let marginData=')]
HANDLER=SOURCE[SOURCE.index('function selectMarginDay(){'):SOURCE.index('function setMarginRange(')]
class MarginFreshness(unittest.TestCase):
 def run_case(self, steps):
  setup="""
const dates={value:'',_html:'',set innerHTML(v){this._html=v;this.value=(v.match(/<option>([^<]+)/)||[])[1]||''},get innerHTML(){return this._html}};
const els={marginDate:dates,marginIndex:{value:'沪深300'},marginKpis:{innerHTML:''},marginPlot:{textContent:''},marginIndexHeading:{textContent:''},marginDayValues:{innerHTML:''}};
const document={getElementById:id=>els[id]};let draws=0,latestOption=null,actions=[];
const chart={dispatchAction(o){actions.push(o.type)},getZr:()=>({on(){}}),setOption(o){latestOption=o;draws++}};
const echarts={init:()=>chart},window={echarts},location={href:'https://example.test/margin.html'},history={replaceState(){}};
let marginData=null,marginChart=null,marginDates=[],marginRange=90,marginFollowLatest=true,marginKey=null,marginOptionsKey=null,collateralData=null;
let marginBalanceDate=null,marginBalanceDelta=null;
const uiNumber=v=>v==null?null:+v,uiEsc=v=>String(v);
function observationWindow(ds,span,end){return {dates:ds.filter(d=>d<=end)}}
function pack(days){marginData={margin:Object.fromEntries(days.map((d,i)=>[d,100+i])),index:{'沪深300':Object.fromEntries(days.map(d=>[d,4000]))}}}
"""
  code=setup+RENDER+HANDLER+DRAW+'\n'+steps+'\nconsole.log(JSON.stringify({selected:dates.value,readout:els.marginDayValues.innerHTML,actions,follow:marginFollowLatest,draws,last:latestOption.series[0].data.at(-1),data:latestOption.series.map(s=>s.data),axes:latestOption.xAxis.map(x=>x.data),tip:latestOption.tooltip.formatter([{dataIndex:0}])}));'
  result=subprocess.run(['node','-'],input=code,text=True,capture_output=True,check=True)
  return json.loads(result.stdout)
 def test_default_tracks_new_day_without_manual_refresh(self):
  r=self.run_case("pack(['2026-11-26','2026-11-27']);drawMargin();pack(['2026-11-26','2026-11-27','2026-11-30']);drawMargin();")
  self.assertEqual(r['selected'],'2026-11-30')
  self.assertIn('102',r['readout']);self.assertEqual(r['actions'],[])
 def test_explicit_historical_selection_is_preserved(self):
  r=self.run_case("pack(['2026-11-26','2026-11-27']);drawMargin();dates.value='2026-11-26';selectMarginDay();pack(['2026-11-26','2026-11-27','2026-11-30']);drawMargin();")
  self.assertEqual(r['selected'],'2026-11-26');self.assertFalse(r['follow'])
 def test_reselect_latest_resumes_tracking(self):
  r=self.run_case("pack(['2026-11-26','2026-11-27']);drawMargin();dates.value='2026-11-26';selectMarginDay();dates.value='2026-11-27';selectMarginDay();pack(['2026-11-26','2026-11-27','2026-11-30']);drawMargin();")
  self.assertEqual(r['selected'],'2026-11-30');self.assertTrue(r['follow'])
 def test_removed_historical_selection_falls_back_latest(self):
  r=self.run_case("pack(['2026-11-26','2026-11-27']);drawMargin();dates.value='2026-11-26';selectMarginDay();pack(['2026-11-27','2026-11-30']);drawMargin();")
  self.assertEqual(r['selected'],'2026-11-30');self.assertTrue(r['follow'])
 def test_same_values_skip_chart_rerender_same_day_corrections_do_not(self):
  r=self.run_case("pack(['2026-11-26','2026-11-27']);drawMargin();drawMargin();marginData.margin['2026-11-27']=125;drawMargin();drawMargin();")
  self.assertEqual(r['draws'],2);self.assertEqual(r['last'],125)
 def test_three_series_share_dates_and_missing_observations_stay_null(self):
  r=self.run_case("pack(['2026-11-26','2026-11-27']);collateralData={days:{'2026-11-26':{pct:254.51}}};drawMargin();")
  self.assertEqual(r['data'],[[100,101],[254.51,None],[4000,4000]])
  self.assertEqual(r['axes'],[['2026-11-26','2026-11-27']]*3)
  self.assertIn('254.51%',r['tip']);self.assertIn('沪深300',r['tip']);self.assertIn('担保比例</span><span class="margin-summary-value">—',r['readout'])
 def test_user_selector_and_chart_share_explicit_handler(self):
  self.assertIn('id="marginDate" onchange="selectMarginDay()"',SOURCE)
  self.assertIn("document.getElementById('marginDate').value=date;selectMarginDay()",SOURCE)
 def test_keyboard_uses_selected_date_without_opening_tooltip(self):
  r=self.run_case("pack(['2026-11-26','2026-11-27']);drawMargin();marginKeyboard({key:'Home',preventDefault(){}});")
  self.assertEqual(r['selected'],'2026-11-26');self.assertEqual(r['actions'],[])
 def test_visibility_refresh_and_failure_retention_remain(self):
  for value in ['setInterval(refreshCombinedIfVisible,refreshInterval)',"document.addEventListener('visibilitychange',refreshCombinedIfVisible)","addEventListener('pageshow',refreshCombinedIfVisible)",'if(marginBusy)return','保留上次可用数据']:
   self.assertIn(value,SOURCE)
if __name__=='__main__':unittest.main()
