import copy, datetime as dt, hashlib, json, subprocess, unittest
from pathlib import Path
import ic_mo_engine as e
import ic_mo_forward_watch as watch
import ic_mo_gross4_upgrade as upgrade
import ic_mo_update as update
from ic_mo_coordinator import ready
from ic_mo_iv import RULE_VERSION

ROOT=Path(__file__).resolve().parents[1]
DAY='2026-12-08'; PUT='MO2612-P-4750'; IC='IC2612'

def fixture(n, delta=-.15, mark=50, allow=True, equity=6000000):
    q=dict(close=mark,settle=mark,volume=4000,prior_volume=4000,oi=200,delta=delta,days=30,strike=4750,expiry='2027-01-07')
    fut={IC:dict(close=5000,settle=5000,days=10,expiry='2026-12-18')}
    snap=dict(date=DAY,asof=DAY+'T15:00:00+08:00',index500=5000,index1000=5000,ma250=5100,futures=fut,options={PUT:q},atm_iv={'value':.20 if allow else .35},mo_iv_gate_enabled=True)
    st=dict(date='2026-12-07',cash=equity-n*mark*100,equity=equity,cumf=0,peak=equity,cool=0,b=0,c=0,cinfo={},d=0,danchor=0,futures={IC:10},options={PUT:n},fprev={IC:5000},rolling_exits=[])
    return st,snap

class Gross4(unittest.TestCase):
    def test_passive_overage_and_new_order_cap(self):
        st,q=fixture(49)
        new,tr=e.step(st,q,q,DAY)
        self.assertEqual(new['options'],{PUT:49})
        self.assertEqual(tr['trades'],[])
        old,tr=e.step(st,q,q,DAY,gross_cap_force_reduce=True)
        self.assertEqual(old['options'],{PUT:29})
        self.assertEqual(tr['trades'][0]['tag'],'exposure_cap_reduce')
        st,q=fixture(44)
        new,tr=e.step(st,q,q,DAY)
        self.assertEqual(new['options'],{PUT:48})
        self.assertEqual(tr['trades'][0]['quantity'],4)

    def test_net_delta_and_market_value_still_force(self):
        # Normal Delta trims may already consume the sell allowance; the risk check must still ask to reduce.
        st,q=fixture(49,-.98,50,False)
        q['index1000']=10000
        _,tr=e.step(st,q,q,DAY)
        self.assertTrue(any(t['tag']=='exposure_cap_reduce' for t in tr['attempts']))
        st,q=fixture(60,-.1,400,False)
        _,tr=e.step(st,q,q,DAY)
        self.assertTrue(any(t['tag']=='exposure_cap_reduce' for t in tr['attempts']))

    def test_version_rollover_without_rewriting_history_or_clocks(self):
        p=json.loads((ROOT/'data/ic_mo_strategy.json').read_bytes())
        before=subprocess.check_output(['git','show','f1ca438:data/ic_mo_strategy.json'],cwd=ROOT)
        src=json.loads(before)
        n=upgrade.migrate(src,'2026-12-08T21:00:00+08:00',hashlib.sha256(before).hexdigest())
        self.assertEqual(p['rule_version'],RULE_VERSION)
        self.assertEqual(p['config'],src['config'])
        self.assertEqual(p['policy']['execution_effective_date'],'2026-12-09')
        self.assertFalse(p['policy']['gross_cap_force_reduce'])
        for k in ('state','history','history_refresh','history_live','latest','updated','previous_signal'):
            self.assertEqual(p[k],src[k])
        self.assertEqual({k:v for k,v in p['simulation'].items() if k!='rule_version'}, {k:v for k,v in src['simulation'].items() if k!='rule_version'})
        for phase in ('close','preview'):
            self.assertEqual({k:v for k,v in p[phase].items() if k!='rule_version'}, {k:v for k,v in src[phase].items() if k!='rule_version'})
            self.assertTrue(ready(p,phase,DAY))
        self.assertEqual(p[watch.KEY]['seed']['state'],src['simulation']['state'])
        self.assertEqual(p[watch.KEY]['variants_hash'],watch.digest(watch.VARIANTS))
        old=(ROOT/p['history_refresh']['path']).read_bytes()
        self.assertEqual(old,subprocess.check_output(['git','show','f1ca438:'+p['history_refresh']['path']],cwd=ROOT))
        self.assertEqual(n['signal_history'],p['signal_history'])
        with self.assertRaises(ValueError):upgrade.migrate(p,'x','x')
        self.assertEqual(update.run(ROOT,'close',dt.datetime.fromisoformat('2026-12-08T21:00:00+08:00'),get=lambda *_: self.fail('network access'))['state'],'already_current')

    def test_dashboard_entry_and_copy(self):
        html=(ROOT/'futures-preview.html').read_text(); shell=(ROOT/'dashboard.html').read_text(); js=(ROOT/'ic_mo_panel.js').read_text()
        rev=html.split('ic_mo_panel.js?v=',1)[1].split('"',1)[0]
        self.assertIn("'futures-preview.html':'"+rev+"'",shell)
        self.assertIn('新增后不得超过净资产4倍，已有持仓超出4倍不因此减仓',html)
        self.assertIn('只暂停新增，不因此减仓',js)
