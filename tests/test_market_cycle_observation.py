import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import market_cycle as cycle
import market_cycle_observation as watch


class IndexObservationTests(unittest.TestCase):
    def test_distinct_inputs_and_exact_lags(self):
        d0 = dt.date(2025, 1, 1)
        days = [(d0 + dt.timedelta(days=i)).isoformat() for i in range(330)]
        prices = {c:[{'date':d,'close':float(100+j+i/10)} for i,d in enumerate(days)]
                  for j,c in enumerate(watch.INDEX)}
        balance = {d:float(100+i) for i,d in enumerate(days)}
        funds = {fund for _,_,group in watch.INDEX.values() for fund in group}
        etf = {'days':{},'quotes':{}}
        for i,d in enumerate(days):
            etf['days'][d] = {f:{'stat_date':d, 'tot_vol_wan':100+i} for f in funds}
            etf['quotes'][d] = {f:{'volume_hand':100,'amount_yuan':10000,'close':1} for f in funds}
        sse = {d:3000+i for i,d in enumerate(days)}
        # Date-mismatched ETF data is not swapped for an older day; current-date values are ignored.
        etf['days'][days[-3]]['159915']['stat_date'] = days[-2]
        balance[days[-1]] = 1e12
        p = watch.build_observation(prices,days[-1],balance,etf,{},sse)
        self.assertEqual(set(p['indices']),set(watch.INDEX))
        self.assertEqual((p['t1'],p['t2']),(days[-2],days[-3]))
        self.assertAlmostEqual(p['margin20'],(428/408-1)*100)
        self.assertAlmostEqual(p['indices']['sh000016']['flow5'],5/427*100)
        self.assertIsNone(p['indices']['sz399006']['flow5'])
        self.assertIsNone(p['indices']['sh000300']['rule']['confirmation'])
        self.assertEqual(p['indices']['sh000905']['rule']['window'],63)
        self.assertIsNone(p['indices']['sh000688']['product'])
        self.assertNotIn('rule',p['indices']['sh000688'])
        self.assertAlmostEqual(p['style']['spread'],3329-prices['sz399006'][-1]['close'])
        for c, rows in prices.items():
            closes=[r['close'] for r in rows[-60:]]
            self.assertAlmostEqual(p['indices'][c]['bias']['60'],(closes[-1]/(sum(closes)/60)-1)*100)
        self.assertIsNone(watch.build_observation(prices,days[-1],{},etf,{}, {})['style'])

    def test_basis_requires_two_maturities_and_respects_holidays(self):
        day='2026-12-02'; calendar=['2026-12-01',day,'2026-12-03']
        with patch.object(watch,'future_expiry',side_effect=lambda day: day):
            got=watch.basis30('IC',100,{'IC2612':99,'IC2701':97,'IF2612':1},day,calendar)
            self.assertAlmostEqual(got,(.01+.02*(30-16)/(44-16))*365/30*100)
            self.assertIsNone(watch.basis30('IC',100,{'IC2701':97},day,calendar))
        self.assertEqual(watch.contract_expiry(2026,2,('2026-02-13','2026-02-24')),dt.date(2026,2,24))

    def test_auxiliary_failure_does_not_overwrite_core(self):
        legacy={'status':'ok','as_of':'2026-12-03','latest':{'scores':{'top':{'score':0},'bottom':{'score':50}}}}
        prior={'markets':{'cn':{**legacy,'index_observation':{'as_of':'2026-12-02'}},'us':legacy}}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'cycle.json';path.write_text(json.dumps(prior))
            with patch.object(cycle,'fetch',return_value={'history':[]}), patch.object(cycle,'build_market',side_effect=lambda *a:dict(legacy)), patch.object(cycle,'observe_cn',side_effect=ValueError('aux failed')):
                self.assertTrue(cycle.collect(path,dt.datetime(2026,12,4,8,20,tzinfo=cycle.TZ)))
            data=json.loads(path.read_text())['markets']
        self.assertEqual(data['cn']['latest']['scores'],legacy['latest']['scores'])
        self.assertEqual(data['cn']['index_observation'],{'as_of':'2026-12-02','stale':True})
        self.assertNotIn('index_observation',data['us'])
