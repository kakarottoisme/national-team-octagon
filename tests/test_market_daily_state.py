import copy
import datetime as dt
import io
import json
from pathlib import Path
import subprocess
import unittest
from contextlib import redirect_stdout
import market_turnover as m

class DailyState(unittest.TestCase):
    def packet(self):
        d=m.empty();d['minutes']['2026-12-21']=m.series('2026-12-21',{t:m.YI for t in m.TIMES},m.TIME_URL,{'amount_yi':241});d['latest']='2026-12-21'
        return d

    def test_complete_without_daily_is_pending_and_degraded(self):
        d=self.packet();now=dt.datetime(2026,12,21,16,tzinfo=m.TZ)
        self.assertEqual(m.integrity_state(d,d['latest']),'pending_daily')
        self.assertEqual(m.recent_gaps(d,now)[0]['reason'],'pending_daily')
        with redirect_stdout(io.StringIO()) as log:m.audit_log(d,now,[],False)
        record=json.loads(log.getvalue());self.assertEqual(record['state'],'degraded');self.assertEqual(record['integrity_state'],'pending_daily')
        d['daily'][d['latest']]={'amount_yi':241}
        self.assertEqual(m.integrity_state(d,d['latest']),'verified');self.assertFalse(m.recent_gaps(d,now))
        d['daily'][d['latest']]={'amount_yi':242};self.assertEqual(m.integrity_state(d,d['latest']),'daily_mismatch')

    def test_next_day_old_missing_daily_still_is_pending(self):
        d=self.packet();self.assertEqual(m.recent_gaps(d,dt.datetime(2026,12,22,10,tzinfo=m.TZ))[0]['reason'],'pending_daily')

    def test_frontend_pending_visible_no_synthetic_amount(self):
        source=(Path(__file__).resolve().parents[1]/'index.html').read_text()
        code=source[source.index('function marketIntegrity('):source.index('let refreshQueued=')]
        js="""const assert=require('assert');let view='live',marketRenderKey=null,marketLoadFailed=false;
const uiNumber=v=>v==null?null:+v,elements={},document={getElementById:id=>elements[id]||(elements[id]={}),querySelector:s=>({previousElementSibling:elements[s]||(elements[s]={})})},marketCharts=[null,null];
let MARKET={latest:'2026-12-21',minutes:{'2026-12-21':{date:'2026-12-21',complete:true,t:['1500'],five_t:['1500'],five_cumulative_yi:[110],amount_yi:110}},daily:{}};
for(let i=1;i<=20;i++){let day='2026-11-'+String(i).padStart(2,'0');MARKET.daily[day]={amount_yi:100};MARKET.minutes[day]={complete:true,t:['1500'],five_t:['1500'],five_cumulative_yi:[100],amount_yi:100};}
"""+code+"""
const before=JSON.stringify(MARKET);drawMarket(null,'2026-12-21');
assert.equal(elements['#marketAmount'].textContent,'分时成交额 · 待日线核验');assert.equal(elements['#marketRatio'].textContent,'同时点倍数 · 待日线核验');assert.equal(elements.marketRatio.innerHTML,'1.10<small>×</small>');
assert.equal(elements.marketTodayTotalLabel.textContent,'分时合计 · 待日线核验');assert.equal(JSON.stringify(MARKET),before);
MARKET.daily['2026-12-21']={amount_yi:110};drawMarket(null,'2026-12-21');assert.equal(elements['#marketAmount'].textContent,'分时成交额 · 已核验');assert.equal(elements.marketTodayTotalLabel.textContent,'今日总成交额');
MARKET.daily['2026-12-21']={amount_yi:111};drawMarket(null,'2026-12-21');assert.equal(elements.marketRatio.textContent,'暂不计算');
MARKET.minutes['2026-11-01'].amount_yi=90;assert.equal(marketSelection().ratio,null);
"""
        result=subprocess.run(['node','-'],input=js,text=True,capture_output=True);self.assertEqual(result.returncode,0,result.stderr)

if __name__=='__main__':unittest.main()
