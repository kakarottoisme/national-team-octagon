"""Forward-only D limit rollout. Preserve every issued record and the complete ledger."""
import argparse, copy, datetime as dt, json
from pathlib import Path
from ic_mo_engine import CFG, D_PROTECTION_FLOOR, D_PROTECTION_MAX
from ic_mo_iv import RULE_VERSION, D_PROTECTION_RULE_VERSION
from ic_mo_update import TZ, next_session, write_json_atomic

ROOT=Path(__file__).resolve().parent


def prepare(src, at):
    if src.get('d_protection_transition') or src['rule_version']!=RULE_VERSION or src['policy']['version']!=RULE_VERSION or src['config']!=CFG:
        raise ValueError('unexpected prior rule or configuration')
    close=src['close']; sim=src['simulation']; day=src['latest']; snap=sim['snapshot']
    if (sim.get('pending') or sim['accounting']!='official-same-close-1' or day!=sim['reviewed_date'] or day!=sim['state']['date'] or day!=snap['date']
        or snap!=src['previous_signal'] or snap!=close['snapshot'] or close['rule_version']!=RULE_VERSION
        or (src.get('preview') or {}).get('snapshot',{}).get('date','')>day):
        raise ValueError('requires a verified close with no newer preview or pending order')
    effective=next_session(dt.date.fromisoformat(day)).isoformat()
    if at.astimezone(TZ).date().isoformat()>=effective:
        raise ValueError('cannot retroactively publish the new rule')
    out=copy.deepcopy(src)
    out.update(rule_version=D_PROTECTION_RULE_VERSION,generation=src['generation']+1)
    out['policy']['version']=D_PROTECTION_RULE_VERSION
    out['d_protection_transition']={'previous_rule':RULE_VERSION,'effective_date':effective,
                                    'coverage_floor':D_PROTECTION_FLOOR,'max_lots':D_PROTECTION_MAX,
                                    'registered_at':at.isoformat(timespec='seconds')}
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    path=ROOT/'data/ic_mo_strategy.json'; raw=path.read_bytes()
    new=prepare(json.loads(raw),dt.datetime.now(TZ))
    if args.apply:
        if path.read_bytes()!=raw:raise ValueError('concurrent packet update')
        write_json_atomic(path,new,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    print(json.dumps(new['d_protection_transition'],ensure_ascii=False))


if __name__=='__main__':main()
