import copy,json,subprocess,unittest
from pathlib import Path
import ic_mo_engine as e, ic_mo_simulation as sim, ic_mo_update as update, ic_mo_forward_watch as watch
from ic_mo_fees import FEE_POLICY
from ic_mo_iv import RULE_VERSION
from ic_mo_roll20_upgrade import migrate
from tests.test_ic_mo_gross4 import fixture, IC

ROOT=Path(__file__).resolve().parents[1];OLD='MO2612-P-4750';NEW='MO2701-P-4750';DAY='2026-12-09'

def example(vol=600,iv=.2,delta=-.4):
    s,q=fixture(8,delta,equity=10_000_000)
    q.update(date=DAY,asof=DAY+'T14:43:20+08:00',delta_kind='implied-intraday',atm_iv={'value':iv})
    q['sources']=[];q['futures'][IC].update(volume=1000)
    q['options'][OLD].update(days=8,volume=vol,prior_volume=6000)
    q['options'][NEW]=dict(q['options'][OLD],days=45,volume=4000,prior_volume=4000,delta=-.45,expiry='2027-01-22')
    s['batches']={IC:[dict(date='2026-12-07',price=5000,qty=10)],OLD:[dict(date='2026-12-07',price=50,qty=8)]}
    return s,q

class Roll20(unittest.TestCase):
    def test_bounds_and_no_sell_no_new(self):
        s,q=example();out,t=e.step(s,q,q,DAY,fee_policy=FEE_POLICY)
        self.assertEqual(out['options'],{OLD:2,NEW:5}) # actual released Delta limits the new order
        permitted,rel,coverage=e.roll_bridge_size({OLD:2},{OLD:6},q['options'],NEW,5000,10_000_000,.20)
        self.assertEqual(permitted,5);self.assertLessEqual((out['options'][NEW]*.45+2*.4)/20,.20)
        self.assertEqual(t['roll_transfer']['filled'],5)
        self.assertEqual([p['fee'] for p in t['trades'] if p['asset']=='option'],[90,75])
        for v,iv,delta in [(0,.2,-.4),(600,.30,-.4),(600,.2,-.03)]:
            a,b=example(v,iv,delta);o,tr=e.step(a,b,b,DAY,fee_policy=FEE_POLICY)
            self.assertNotIn(NEW,o['options']);self.assertNotIn('roll_transfer',tr)
        o,tr=e.step(s,q,q,DAY,roll_cover_floor=0,fee_policy=FEE_POLICY)
        self.assertNotIn(NEW,o['options'])
        s,q=example(2000);o,tr=e.step(s,q,q,DAY,fee_policy=FEE_POLICY)
        self.assertNotIn(OLD,o['options']);self.assertEqual(o['options'][NEW],10)
        self.assertNotIn('roll_transfer',tr) # old fully gone: ordinary 75%, daily buy cap still applies

    def test_open_recalculates_from_actual_open_exit_not_close_plan(self):
        s,q=example();after,rec=sim.record(s,q,'close',{'fee_policy':FEE_POLICY})
        nominal=10_000_000
        for oldvol,want in [(100,0),(300,2)]:
            snap=copy.deepcopy(q);snap['date']='2026-12-10';snap['asof']='2026-12-10T09:30:00+08:00';snap['options'][OLD]['volume']=oldvol
            book={'state':copy.deepcopy(s),'events':[],'pending':{'signal_date':DAY,'ic_target':after['futures'],'mo_target':after['options'],'roll_transfer':rec['roll_transfer'],'record':{k:rec[k] for k in ('b','c','d','cinfo','cool')}}}
            self.assertTrue(sim.correct({'simulation':book},snap,{'fee_policy':FEE_POLICY}));self.assertEqual(book['state']['options'].get(NEW,0),want)
            self.assertTrue(all(t['fee']==abs(t['quantity'])*15 for t in book['events'][0]['trades'] if t['asset']=='option'))

    def test_migration_unchanged_ledger_and_clocks(self):
        raw=subprocess.check_output(['git','show','4ea0813:data/ic_mo_strategy.json'],cwd=ROOT); old=json.loads(raw)
        new=migrate(old,'2026-12-08T21:30:00+08:00','oldsha'); deployed=json.loads(subprocess.check_output(['git','show','0f9aac8:data/ic_mo_strategy.json'],cwd=ROOT)); self.assertEqual(deployed['rule_version'],RULE_VERSION)
        for k in ('close','preview','state','history','history_live','history_refresh','signal_history','updated','latest','previous_signal'):
            self.assertEqual(new[k],old[k]);self.assertEqual(deployed[k],old[k])
        self.assertEqual(new['simulation']['state'],old['simulation']['state']);self.assertEqual(new['simulation']['events'],old['simulation']['events'])
        self.assertEqual(new['policy']['execution_effective_date'],'2026-12-09');self.assertEqual(new['config']['put_cover'],.75);self.assertEqual(new['config']['roll_cover_floor'],.2)
        self.assertEqual(new[watch.KEY]['prior_observation'],old[watch.KEY]);self.assertEqual(new[watch.KEY]['variants_hash'],watch.digest(watch.VARIANTS))

    def test_forward_preview_close(self):
        s,q=example(600);p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes());s['date']=p['latest'];b=p['simulation'];b.update(state=s,events=[]);del p[watch.KEY];self.assertTrue(watch.initialize(p))
        self.assertTrue(sim.preview(p,q,update.holdings,q['asof'],{'fee_policy':FEE_POLICY}));self.assertTrue(watch.apply(p,q,'preview',update.holdings,q['asof']))
        today=copy.deepcopy(q);today.update(asof=DAY+'T15:00:00+08:00',delta_kind='official');self.assertTrue(sim.review(p,today,update.holdings,today['asof'],{'fee_policy':FEE_POLICY}));self.assertTrue(watch.apply(p,today,'close',update.holdings,today['asof']))
        self.assertNotIn('halted',p[watch.KEY]);self.assertEqual(p[watch.KEY]['valid_days'],1);self.assertEqual(p[watch.KEY]['books']['baseline']['state'],p['simulation']['state'])
