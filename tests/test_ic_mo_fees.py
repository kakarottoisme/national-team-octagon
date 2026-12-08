import copy
import unittest

import ic_mo_engine as engine
import ic_mo_forward_watch as watch
import ic_mo_simulation as sim
from ic_mo_fees import FEE_EFFECTIVE_DATE, FEE_POLICY, book_ic_fill, fee_variant, ic_opened_today, trade_fee
from ic_mo_update import holdings

IC, PUT = 'IC2612', 'MO2701-P-6200'
BEFORE, DAY = '2026-12-08', FEE_EFFECTIVE_DATE


def market(day=DAY, hour='14:45:00', spot=6500):
    return dict(date=day, asof=f'{day}T{hour}+08:00', index500=spot, index1000=6500,
                ma250=7000, delta_kind='official' if hour=='15:00:00' else 'implied-intraday',
                atm_iv={'value': .35}, sources=['fixture'], prior_volume_date=BEFORE,
                futures={IC: dict(close=6502.80, settle=6502.80, days=15, volume=1000, expiry='2026-12-24')},
                options={PUT: dict(close=100, settle=100, days=40, expiry='2027-01-18',
                                   strike=6200, delta=-.35, oi=1000, volume=2000, prior_volume=2000)})


def state(puts=0):
    equity=12_000_000
    return dict(date=BEFORE, cash=equity-puts*10000, equity=equity, peak=equity,
                cumf=0, danchor=0, b=0, c=0, cinfo={}, d=0, cool=0,
                futures={IC: 2}, fprev={IC: 6502.80}, options={PUT: puts} if puts else {},
                batches={IC: [dict(date=BEFORE, price=6502.80, qty=2)]} |
                        ({PUT: [dict(date=BEFORE, price=100, qty=puts)]} if puts else {}))


class ExchangeFees(unittest.TestCase):
    def test_rates_and_matching_order(self):
        self.assertEqual(fee_variant(BEFORE), {})
        self.assertEqual(fee_variant(DAY), {'fee_policy': FEE_POLICY})
        book={}
        def fee(asset,code,qty):return trade_fee(asset,code,qty,6502.80,book,FEE_POLICY)
        self.assertEqual(fee('future',IC,1),29.91)
        self.assertEqual(fee('future',IC,-1),29.91)
        book_ic_fill(book,IC,1)
        self.assertEqual(fee('future',IC,-2),329.04)
        self.assertEqual(fee('future','IC2701',-1),29.91)
        book_ic_fill(book,IC,-2)
        self.assertEqual(book,{})
        self.assertEqual(fee('option',PUT,1),15)
        self.assertEqual(fee('option',PUT,-4),60)
        self.assertEqual(trade_fee('option',PUT,-4,100,{}),480)

    def test_open_to_tail_to_close_and_forward_control(self):
        st=state(4); original=copy.deepcopy(st)
        pending=dict(signal_date=BEFORE, ic_target={IC:3}, mo_target={},
                     record={k:st[k] for k in ('b','c','d','cinfo','cool')})
        main=dict(state=st, pending=pending, events=[], preview_executed=None, reviewed_date=None)
        packet={'simulation':main,'signal_history':[]}
        seed=copy.deepcopy(main)
        packet[watch.KEY]=dict(version=watch.VERSION,rule_version=watch.RULE_VERSION,config_hash=watch.digest(engine.CFG),
                               variants_hash=watch.digest(watch.VARIANTS),seed={'date':BEFORE,'state':original},
                               days={},books={name:copy.deepcopy(seed) for name in watch.VARIANTS},
                               valid_days=0,decision_days=0,min_valid_days=60,min_decision_days=10)
        opened=market(hour='09:35:00')
        self.assertTrue(sim.correct(packet,opened,fee_variant(DAY)))
        self.assertTrue(watch.apply(packet,opened,'open',holdings,opened['asof']))
        self.assertEqual([(t['quantity'],t['fee']) for t in main['events'][0]['trades']], [(-4,60),(1,29.91)])
        self.assertEqual(ic_opened_today(main['state'],DAY),{IC:1})
        tail=market()
        self.assertTrue(sim.preview(packet,tail,holdings,tail['asof'],fee_variant(DAY)))
        self.assertTrue(watch.apply(packet,tail,'preview',holdings,tail['asof']))
        self.assertEqual([(t['quantity'],t['fee']) for t in main['events'][1]['trades']], [(-1,299.13)])
        self.assertEqual(ic_opened_today(main['state'],DAY),{})
        self.assertAlmostEqual(main['state']['cumf'],-329.04)
        self.assertAlmostEqual(main['state']['equity'],original['equity']-389.04)
        self.assertEqual(st,original)
        close=market(hour='15:00:00')
        self.assertTrue(sim.review(packet,close,holdings,close['asof'],fee_variant(DAY)))
        self.assertTrue(watch.apply(packet,close,'close',holdings,close['asof']))
        self.assertNotIn('halted',packet[watch.KEY]);self.assertEqual(main['events'][-1]['trades'],[])
        self.assertEqual(packet['close']['trade_fee_policy'],FEE_POLICY)
        self.assertFalse(sim.review(packet,close,holdings,close['asof'],fee_variant(DAY)))

    def test_next_day_position_is_not_today_open(self):
        st=state();st['ic_day_open']={'date':BEFORE,'contracts':{IC:2}}
        q=market(spot=6500);st['futures'][IC]=3
        _, trace=engine.step(st,q,q,DAY,**fee_variant(DAY))
        self.assertEqual([(t['quantity'],t['fee']) for t in trace['trades']], [(-1,29.91)])

    def test_mo_buy_and_expiry_are_distinct(self):
        st=state();q=market();q['atm_iv']['value']=.20
        _,trace=engine.step(st,q,q,DAY,**fee_variant(DAY))
        buys=[t for t in trace['trades'] if t['asset']=='option' and t['quantity']>0]
        self.assertTrue(buys);self.assertTrue(all(t['fee']==15*t['quantity'] for t in buys))
        q['options'][PUT]['days']=0;_, expiry=sim.mark(state(4),q,True)
        self.assertEqual([(t['tag'],t['fee']) for t in expiry],[('expiry_cash',8)])
