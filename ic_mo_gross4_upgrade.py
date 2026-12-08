"""Forward-only C95 transition: retain the buy cap; do not restate ledger, history or clocks."""
import argparse, copy, datetime as dt, hashlib, json
from pathlib import Path
from ic_mo_engine import CFG
from ic_mo_iv import PREVIOUS_RULE_VERSION, RULE_VERSION
import ic_mo_forward_watch as watch
import ic_mo_simulation as sim
from ic_mo_update import holdings, next_session, write_json_atomic, TZ

ROOT=Path(__file__).resolve().parent

def migrate(p, stamp, old_sha):
    p=copy.deepcopy(p)
    if p['rule_version']!=PREVIOUS_RULE_VERSION or p['policy']['version']!=PREVIOUS_RULE_VERSION or p['config']!=CFG:
        raise ValueError('unexpected source rule/configuration')
    day=p['latest']; book=p['simulation']; origin=p.get(watch.KEY)
    if (book.get('pending') is not None or book['reviewed_date']!=day or book['state']['date']!=day
            or book['asof']!=p['previous_signal']['asof'] or book['before_day']['date']!=day):
        raise ValueError('transition requires a reviewed close and no old pending correction')
    if not origin or origin.get('days') or origin.get('valid_days') or origin.get('seed',{}).get('date')!=day:
        raise ValueError('cannot reseed an existing observation series in this migration')
    if p['history_refresh']['rule_version']!=PREVIOUS_RULE_VERSION:
        raise ValueError('unexpected existing history version')
    for phase in ('preview','close'):
        rec=p[phase]; snap=rec['snapshot']
        if rec['rule_version']!=PREVIOUS_RULE_VERSION or snap['date']!=day:
            raise ValueError('unexpected active record')
        source=book['before_day']['state']
        _,check=sim.record(source,snap,phase)
        for k in ('ic_target','mo_target','trades','before_state','reference_time'):
            if check[k]!=rec[k]:raise ValueError('latest recommendation changed; no silent rewrite: '+phase+' '+k)
        rec['rule_version']=RULE_VERSION
        sim.archive(p,rec,phase)
    effective=next_session(dt.date.fromisoformat(day)).isoformat()
    p.update(rule_version=RULE_VERSION,generation=p['generation']+1)
    p['policy'].update(version=RULE_VERSION, execution_effective_date=effective, gross_cap_force_reduce=False,
        note='C95 固定 Delta 95%；日买10／卖20；旧约禁补买；MO 名义敞口4倍只限制新增')
    book['rule_version']=RULE_VERSION
    p['gross4_transition']={'at':stamp,'execution_effective_date':effective,'previous_rule':PREVIOUS_RULE_VERSION,
                            'previous_packet_sha256':old_sha,'history_preserved':True}
    del p[watch.KEY]
    if not watch.initialize(p):raise ValueError('failed to initialize forward comparison')
    p[watch.KEY]['prior_observation']={'version':origin['version'],'rule_version':PREVIOUS_RULE_VERSION,
        'seed_sha256':origin['seed']['sha256'],'valid_days':0,'decision_days':0}
    return p

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--apply',action='store_true');args=ap.parse_args()
    path=ROOT/'data/ic_mo_strategy.json'; raw=path.read_bytes()
    p=migrate(json.loads(raw),dt.datetime.now(TZ).isoformat(timespec='seconds'),hashlib.sha256(raw).hexdigest())
    if args.apply:
        if path.read_bytes()!=raw:raise ValueError('packet changed concurrently')
        write_json_atomic(path,p,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    print(json.dumps(p['gross4_transition'],ensure_ascii=False))

if __name__=='__main__':main()
