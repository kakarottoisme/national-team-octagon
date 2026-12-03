import copy
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import ic_mo_engine as e
import ic_mo_forward_watch as w
import ic_mo_simulation as s
import ic_mo_update as u

ROOT = Path(__file__).resolve().parents[1]


class ForwardWatch(unittest.TestCase):
    def setUp(self):
        self.packet = json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes())
        self.packet.pop(w.KEY, None)
        self.base = self.packet['previous_signal']
        self.day = u.next_session(dt.date.fromisoformat(self.base['date']))
        self.old = next(iter(self.packet['simulation']['state']['options']))

    def market(self, hour=14):
        q = copy.deepcopy(self.base)
        q.update(date=self.day.isoformat(), asof=dt.datetime.combine(self.day, dt.time(hour, 45 if hour==14 else 0), tzinfo=u.TZ).isoformat(),
                 delta_kind='implied-intraday' if hour==14 else 'official', atm_iv={'value':.29})
        return u.bind_prior_volume(q, self.base)

    def test_capacity_provenance(self):
        self.base['options'][self.old].update(volume=1334, prior_volume=900)
        q = self.market(); q['options'][self.old]['volume']=1469
        self.assertEqual(q['prior_volume_date'], self.base['date'])
        self.assertEqual(e.contract_capacity(q['options'][self.old]['volume'],q['options'][self.old]['prior_volume']),13)
        self.assertEqual(e.contract_capacity(1469,None),0)
        self.assertEqual(e.contract_capacity(float('inf'),1334),0)
        stale=copy.deepcopy(self.base);stale['date']=(dt.date.fromisoformat(stale['date'])-dt.timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ValueError,'preceding official'):u.bind_prior_volume(q,stale)
        state=copy.deepcopy(self.packet['simulation']['state']);q['options'][self.old]['days']=10
        del q['options'][self.old]['prior_volume']
        after,trace=e.step(state,q,q,q['date'])
        self.assertEqual(after['options'][self.old],state['options'][self.old]);self.assertEqual(trace['attempts'][0]['capacity'],0)

    def test_open_never_uses_final_volume(self):
        base=self.base;day=self.day;old=self.old;base['atm_iv']={'value':.29}
        official=self.market(15);official['options'][old]['volume']=10000
        backfill=u.opening_snapshot(base,day,official=official)
        self.assertIsNone(backfill['options'][old]['volume']);self.assertEqual(backfill['options'][old]['prior_volume'],base['options'][old]['volume'])
        now=dt.datetime.combine(day,dt.time(9,35),tzinfo=u.TZ)
        def source(url):
            out=[]
            for sym in url.split('=',1)[1].split(','):
                a=['0']*42
                if sym.startswith('nf_'):a[0]='6300';a[14]=day.isoformat();a[15]='09:35:00'
                else:a[9]='50';a[32]=f'{day} 09:34:59';a[41]='250'
                out.append('var hq_str_'+sym+'="'+','.join(a)+'";')
            return '\n'.join(out).encode()
        opened=u.opening_snapshot(base,day,get=source,now=now,option_codes={old})
        self.assertEqual(opened['options'][old]['volume'],250);self.assertEqual(opened['options'][old]['close'],50)
        self.assertTrue(opened['options'][old]['quote_time'].endswith('09:34:59+08:00'))
        main=self.packet['simulation'];st=main['state'];main['pending']={'signal_date':base['date'],'ic_target':st['futures'].copy(),'mo_target':{},'record':{k:st[k] for k in ('b','c','d','cinfo','cool')}}
        self.assertTrue(s.correct(self.packet,opened));self.assertEqual(main['state']['option_day_usage']['sell'],2)
        self.assertFalse(s.correct(self.packet,opened));self.assertTrue(s.expire_open_residual(self.packet,day.isoformat()))
        self.assertEqual(main['unfilled_open']['remaining']['mo'][old],-2)

    def test_init_keeps_packet_and_seed_is_not_an_observation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'data').mkdir();f=root/'data/ic_mo_strategy.json';f.write_text(json.dumps(self.packet))
            clock=dt.datetime.fromisoformat(self.base['asof']).replace(hour=18)
            get=Mock(side_effect=AssertionError('initialization must not fetch'))
            self.assertEqual(u.run(root,'watch-init',now=clock,get=get)['state'],'updated')
            before=f.read_bytes();new=json.loads(before);watch=new.pop(w.KEY)
            self.assertEqual(new,self.packet);self.assertEqual(watch['valid_days'],0);self.assertEqual(watch['days'],{})
            self.assertEqual(watch['seed']['state'],self.packet['simulation']['state']);self.assertEqual(watch['seed']['sha256'],w.digest(watch['seed']['state']))
            self.assertEqual(u.run(root,'watch-init',now=clock,get=get)['state'],'already_current');self.assertEqual(f.read_bytes(),before)

    def test_three_independent_forward_books_same_quotes(self):
        p=self.packet;st=p['simulation']['state'];st.update(options={self.old:60},cash=30e6,equity=30e6,peak=30e6,rolling_exits=[])
        st['batches'][self.old]=[{'date':self.base['date'],'qty':60,'price':100,'source':'test'}]
        self.base['options'][self.old]['volume']=10000
        self.assertTrue(w.initialize(p));q=self.market();q['index1000']=6000;q['options'][self.old].update(days=20,delta=-.10,volume=500,close=50)
        new='MO2701-P-6300';self.assertNotEqual(new,self.old)
        self.base['options'][new]['volume']=10000
        q['options'][new].update(days=45,strike=q['index1000']*.95,delta=-.35,volume=10000,oi=1000,close=50,prior_volume=10000)
        stamp=q['asof'];s.preview(p,q,u.holdings,stamp);self.assertTrue(w.apply(p,q,'preview',u.holdings,stamp));self.assertFalse(w.apply(p,q,'preview',u.holdings,stamp))
        watch=p[w.KEY];self.assertNotIn('halted',watch);self.assertEqual(watch['valid_days'],0)
        self.assertIn(self.old,watch['books']['weak_exit_015']['state']['rolling_exits']);self.assertNotIn(self.old,watch['books']['baseline']['state']['rolling_exits'])
        self.assertNotIn(new,watch['books']['weak_exit_015']['state']['options'])
        official=copy.deepcopy(q);official.update(delta_kind='official',asof=q['date']+'T15:00:00+08:00')
        s.review(p,official,u.holdings,official['asof']);self.assertTrue(w.apply(p,official,'close',u.holdings,official['asof']))
        watch=p[w.KEY];self.assertNotIn('halted',watch);self.assertEqual(watch['valid_days'],1)
        self.assertEqual(watch['days'][q['date']]['preview']['snapshot_sha256'],w.digest(q))
        self.assertEqual(watch['books']['baseline']['state'],p['simulation']['state'])
        self.assertTrue(watch['days'][q['date']]['decision_diff']);self.assertEqual(watch['decision_days'],1)
        self.assertFalse(watch['ready_for_review']);self.assertFalse(w.apply(p,official,'close',u.holdings,official['asof']))

    def test_no_tail_is_not_valid(self):
        p=self.packet;self.assertTrue(w.initialize(p));q=self.market(15)
        s.review(p,q,u.holdings,q['asof']);self.assertTrue(w.apply(p,q,'close',u.holdings,q['asof']))
        watch=p[w.KEY];self.assertNotIn('halted',watch);self.assertFalse(watch['days'][q['date']]['valid']);self.assertEqual(watch['valid_days'],0)
