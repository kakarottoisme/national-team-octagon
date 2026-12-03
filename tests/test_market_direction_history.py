"""Historical sample truthfulness, complete date attempt and independent re-sum."""
import copy
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import unittest
import market_direction_history as h

ROOT=Path(__file__).resolve().parents[1]


def sample(code='000001.SZ',day='20261201',amount=100,outer=60,inner=40,listed='19910403'):
    return {'股票代码':code,'新股上市日期':listed,f'成交额[{day}]':amount,
            f'外盘成交量[{day}]':outer,f'内盘成交量[{day}]':inner,f'成交量[{day}]':outer+inner}


class DirectionHistory(unittest.TestCase):
    def meta(self):
        return {'date':'2026-12-01','collected_at':'2026-12-03T20:00:00+08:00','sha256':'a'*64,'query':'dated fields'}

    def rows(self):
        return [sample(),sample('600519.SH',amount=100,outer=20,inner=80),sample('920002.BJ',amount=100)]

    def test_independent_formula_not_cross_stock_shares(self):
        rows=self.rows();before=copy.deepcopy(rows)
        r=h.summarize('2026-12-01',rows,self.meta(),{'amount_yi':.000003,'source_url':'source'})
        self.assertAlmostEqual(r['estimated_net_yi'],-.0000002)
        self.assertEqual(rows,before);self.assertFalse(r['complete']);self.assertFalse(r['historical_universe_verified'])
        self.assertIsNone(r['reference_time']);self.assertEqual(r['reference_period'],'provider_daily_total')

    def test_wrong_date_duplicate_non_a_and_large_scope_error_rejected(self):
        for rows in [self.rows()+[self.rows()[0]],self.rows()+[sample('510300.SH')]]:
            with self.assertRaises(ValueError):h.summarize('2026-12-01',rows,self.meta(),{'amount_yi':.000003})
        with self.assertRaises(ValueError):h.summarize('2026-12-01',self.rows(),self.meta(),{'amount_yi':10})
        with self.assertRaises(ValueError):h.summarize('2026-11-30',self.rows(),self.meta(),{'amount_yi':.000003})

    def test_future_listing_excluded_missing_not_zero_or_scaled(self):
        rows=self.rows()+[sample('688845.SH',listed='20261202')]
        missing=sample('300001.SZ',amount=None);rows.append(missing)
        r=h.summarize('2026-12-01',rows,self.meta(),{'amount_yi':.000003})
        self.assertEqual(r['excluded_not_listed'],['688845.SH']);self.assertIn('300001.SZ',r['missing'])
        self.assertEqual(r['covered'],3);self.assertEqual(r['expected'],4);self.assertFalse(r['input_coverage_complete'])
        self.assertEqual(r['covered_amount_yi'],.000003)

    def test_saved_every_requested_day_independent_amount_and_net(self):
        d=json.loads((ROOT/'data/market_direction_history.json').read_text())
        original=json.loads((ROOT/'data/history.json').read_text())
        self.assertEqual(d['requested_dates'],sorted(original))
        self.assertEqual(set(d['days'])|set(d['blocked']),set(original))
        self.assertTrue({'2026-11-30','2026-12-01','2026-12-02'}.issubset(d['days']))
        for day,row in d['days'].items():
            self.assertEqual(row['date'],day);self.assertLessEqual(abs(row['amount_difference_pct']),1)
            self.assertFalse(row['complete']);self.assertFalse(row['is_actual_trade_direction_amount'])
            self.assertEqual(row['covered']+len(row['missing']),row['expected'])
            self.assertIsNone(row['reference_time']);self.assertEqual(row['formula'],h.FORMULA)
            self.assertEqual(set(row['exchange_counts']),{'SH','SZ','BJ'})

    def test_current_quote_wins_and_hist_missing_never_borrows_latest(self):
        source=(ROOT/'index.html').read_text();code=source[source.index('function drawDirection('):source.index('function marketSelection(')]
        js=r'''const assert=require('assert'),els={},document={getElementById:k=>els[k]||(els[k]={})};
const uiNumber=v=>v==null?null:+v;let view='live',directionLoadFailed=false;
const DIRECTION={latest:'2026-12-03',days:{'2026-12-03':{estimated_net_yi:-511.94,complete:true,phase:'close',reference_time:'2026-12-03T15:00:00+08:00',covered:5582,expected:5582}}};
const DIRECTION_HISTORY={days:{'2026-12-03':{estimated_net_yi:999,covered:5500,expected:5600},'2026-12-01':{estimated_net_yi:-100,covered:5500,expected:5600,phase:'historical_close'}}};
'''+code+r'''
drawDirection();assert(els.marketNet.innerHTML.includes('-511.9'));assert(!els.marketNet.innerHTML.includes('历史样本'));
view='2026-12-03';drawDirection(view);assert(els.marketNet.innerHTML.includes('-511.9'));
view='2026-12-01';drawDirection(view);assert(els.marketNet.innerHTML.includes('-100.0'));assert(!els.marketNet.innerHTML.includes('历史样本'));assert(els.marketNet.title.includes('未完全核验'));
view='2026-11-30';drawDirection(view);assert.equal(els.marketNet.innerHTML,'暂无数据');assert(!els.marketNetInfo.textContent.includes('12-03'));
'''
        r=subprocess.run(['node','-'],input=js,text=True,capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr)

if __name__=='__main__':unittest.main()
