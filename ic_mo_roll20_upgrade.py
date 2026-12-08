"""Forward switch only: preserve C95 records, positions, cost and original clocks."""
import copy, datetime as dt, hashlib, json
from pathlib import Path
from ic_mo_engine import CFG
from ic_mo_iv import PRIOR_C95_RULE_VERSION, RULE_VERSION, STRATEGY_CODE
from ic_mo_update import TZ, next_session, write_json_atomic
import ic_mo_forward_watch as watch


def migrate(src, stamp, old_sha):
    if src['rule_version'] != PRIOR_C95_RULE_VERSION or src['config'] != {k:(.95 if k=='put_cover' else v) for k,v in CFG.items() if k!='roll_cover_floor'}:
        raise ValueError('unexpected prior strategy or configuration')
    p=copy.deepcopy(src); day=p['latest']; book=p['simulation']; old=p.pop(watch.KEY)
    if book.get('pending') or book['state']['date']!=day or book['reviewed_date']!=day or book['asof']!=p['previous_signal']['asof'] or old.get('days'):
        raise ValueError('requires latest reviewed close, no pending correction, and no completed comparison to overwrite')
    effective=next_session(dt.date.fromisoformat(day)).isoformat()
    p.update(rule_version=RULE_VERSION,strategy_code=STRATEGY_CODE,config=copy.deepcopy(CFG),generation=p['generation']+1)
    p['policy'].update(version=RULE_VERSION,strategy_code=STRATEGY_CODE,put_cover=CFG['put_cover'],roll_cover_floor=CFG['roll_cover_floor'],execution_effective_date=effective,note='R7520 固定75%；滚动退出低于20%可提前接保；买10／卖20，旧约禁补买')
    p['roll20_transition']={'at':stamp,'previous_rule':PRIOR_C95_RULE_VERSION,'previous_cover':src['config']['put_cover'],'previous_packet_sha256':old_sha,'execution_effective_date':effective}
    book['rule_version']=RULE_VERSION
    if not watch.initialize(p):raise ValueError('forward comparison could not initialize')
    p[watch.KEY]['prior_observation']=old
    return p

if __name__=='__main__':
    path=Path(__file__).resolve().parent/'data/ic_mo_strategy.json';raw=path.read_bytes()
    p=migrate(json.loads(raw),dt.datetime.now(TZ).isoformat(timespec='seconds'),hashlib.sha256(raw).hexdigest())
    if path.read_bytes()!=raw:raise ValueError('packet changed concurrently')
    write_json_atomic(path,p,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    print(json.dumps(p['roll20_transition'],ensure_ascii=False))
