#!/usr/bin/env python3
"""Migrate the published B01 packet to C95 using only saved official snapshots."""
import argparse
import copy
import datetime as dt
import gzip
import hashlib
import json
import shutil
from pathlib import Path

import ic_mo_b01_upgrade as b01
import ic_mo_capacity_upgrade as ledger
import ic_mo_engine as engine
import ic_mo_forward_watch as watch
import ic_mo_history as store
import ic_mo_history_refresh as hist
import ic_mo_iv as iv
import ic_mo_simulation as sim
import ic_mo_update as update
from market_calendar import TZ

ROOT = Path(__file__).resolve().parent
PREFIX = 'data/ic_mo_archive/'
ARCHIVE = PREFIX + 'c95-close-history.json'
BEFORE = PREFIX + 'before-c95-upgrade.json'
DATABASE = PREFIX + 'c95-versions.sqlite3'
AUDIT = PREFIX + 'c95-verification.json'
CAPS = (10, 20)
COVER = .95


def migrate(source, frozen, extras, benchmark, at):
    p = copy.deepcopy(source)
    version = iv.RULE_VERSION
    if p['rule_version'] != b01.VERSION or engine.CFG != dict(p['config'], put_cover=COVER):
        raise ValueError('migration must change only B01 put_cover to 95%')
    day = p['latest']
    saved = p['previous_signal']
    old_sim = p['simulation']
    if any(d != day for d in (saved['date'], p['state']['date'], old_sim['reviewed_date'], old_sim['state']['date'], p['close']['snapshot']['date'])):
        raise ValueError('latest packet date mismatch')
    if old_sim.get('pending') or saved['asof'] != old_sim['asof']:
        raise ValueError('unresolved old-day correction or mismatched close mark')
    snaps = list(frozen['snapshots'])
    if len(snaps) != len(benchmark):
        raise ValueError('frozen inputs and research benchmark differ in length')
    for raw in extras:
        snap = copy.deepcopy(raw)
        if snap['delta_kind'] != 'official' or not snap['sources'][0].get('sha256') or not snap['asof'].startswith(snap['date']+'T15:00:00'):
            raise ValueError('supplement requires saved verified official close')
        snap = update.bind_prior_volume(snap, snaps[-1])
        for q in snap['options'].values():
            if q['prior_volume'] is None:
                q['prior_volume'] = 0  # no preceding quote, zero active capacity
        snaps.append(snap)
    if snaps[-1]['date'] != day or snaps[-1]['asof'] != saved['asof'] or snaps[-1]['sources'][0]['sha256'] != saved['sources'][0]['sha256']:
        raise ValueError('no verified contiguous official snapshots through latest close')
    final, rows = ledger.replay(snaps, frozen['initial'], version=version, day_caps=CAPS, put_cover=COVER)
    for row, ref in zip(rows, benchmark):
        for k, v in [('date','date'), ('futures','f'), ('options','o')]:
            assert row[k] == ref[v], (row['date'],k)
        assert abs(row['equity'] - ref['e']) < 1e-5, row['date']
        assert [t for t in row['trades'] if t['asset']=='option'] == ref['put_trades'], row['date']
        assert row['coverage'] == ref['coverage'] or abs(row['coverage'] - ref['coverage']) < 1e-10, row['date']
    audit = ledger.audit(rows, snaps, day_caps=CAPS)
    prev, _ = ledger.replay(snaps[:-1], frozen['initial'], version=version, day_caps=CAPS, put_cover=COVER)
    close_snap = update.bind_prior_volume(copy.deepcopy(saved), snaps[-2])
    close_snap['mo_iv_gate_enabled'] = True
    after, close = sim.record(prev, close_snap, 'close')
    assert abs(after['equity']-final['equity']) < 1e-5
    assert after['futures']==final['futures'] and after['options']==final['options']
    close.update(published_at=at, expected=update.holdings(prev, close_snap),
                 review={'execution':'rebase_close_reference_only','correction_next_open':False,'preview_available':False},
                 order_note='C95 历史末态衔接，不重复执行已结束的信号')
    sim.preserve_signal_time(close,p['close'],at)
    assert close['display_published_at']
    preview = None
    archived_preview = p.get('preview')
    if archived_preview and archived_preview['snapshot']['date']==day:
        quote=update.bind_prior_volume(copy.deepcopy(archived_preview['snapshot']),snaps[-2])
        quote['mo_iv_gate_enabled']=True
        _,preview=sim.record(prev,quote,'preview')
        preview.update(published_at=at,expected=update.holdings(prev,quote),
                       basis='historical_preview_recalculation',order_note='原尾盘行情下的 C95 重算，仅供参考，不重放成交')
        sim.preserve_signal_time(preview,archived_preview,at)
        assert preview['display_published_at']
    effective = update.next_session(dt.date.fromisoformat(day)).isoformat()
    metrics = hist.metrics(rows)
    old = p['history_refresh']
    p.update(rule_version=version,strategy_code=iv.STRATEGY_CODE,config=copy.deepcopy(engine.CFG),
             basis='2022-07-22 起 400 万元；C95 固定 Delta 95% 官方同日收盘历史与后续尾盘执行账本',
             state=copy.deepcopy(final),previous_signal=close_snap,close=close,preview=preview,latest=day,updated=at,
             generation=p['generation']+1,signal_history=[],history_live=[],
             history=[{'date':r['date'],'trades':r['trades'],'rule_version':version} for r in rows[-90:]])
    p['simulation']={'version':sim.VERSION,'origin':'c95_history_terminal','origin_asof':close_snap['asof'],
        'rebased_at':at,'rule_version':version,'state':copy.deepcopy(final),
        'events':[{'date':day,'asof':close_snap['asof'],'phase':'history_rebase','trades':[],'equity':final['equity']}],
        'before_day':{'date':day,'state':copy.deepcopy(prev)},'preview_executed':old_sim.get('preview_executed'),
        'reviewed_date':day,'pending':None,'asof':close_snap['asof'],'snapshot':close_snap,'holdings':update.holdings(final,close_snap)}
    p['policy'].update(version=version,strategy_code=iv.STRATEGY_CODE,execution_effective_date=effective,
        authorized_at=at,put_cover=COVER,reference=close_snap['atm_iv'],
        note='C95 固定 Delta 95%；日买10／卖20分别累计，滚动退出旧约不得补买')
    p['history_refresh']={'schema':store.SCHEMA,'rule_version':version,'start':rows[0]['date'],'end':day,'days':len(rows),
        'path':ARCHIVE,'old_path':old['path'],'old_metrics':old['metrics'],'database':DATABASE,'before_packet':BEFORE,
        'basis':'official_same_close_proxy','generated_at':at,'metrics':metrics,'terminal_state':copy.deepcopy(final)}
    p['forward_rebase']={'date':day,'at':at,'rule_version':version,'basis':'historical_close_proxy_to_forward',
        'old_packet':BEFORE,'note':'旧包完整归档；不重复执行当日信号'}
    for phase in ('preview','close'):
        if p[phase]:
            sim.archive(p,p[phase],phase)
    previous_watch=p.pop(watch.KEY,None)
    assert watch.initialize(p)
    if previous_watch:
        p[watch.KEY]['prior_observation']={'path':BEFORE,'version':previous_watch['version'],
            'seed_sha256':previous_watch['seed']['sha256'],'valid_days':previous_watch['valid_days'],'decision_days':previous_watch['decision_days']}
    result={'strategy_code':iv.STRATEGY_CODE,'rule_version':version,'research_parity_days':len(benchmark),
        'verification':audit,'extension_sources':[{'date':s['date'],**s['sources'][0]} for s in extras],
        'metrics':metrics,'execution_effective_date':effective,
        'terminal':{k:final[k] for k in ('date','equity','cash','futures','options')},
        'preserved_signals':{k:{v:p[k][v] for v in ('reference_time','display_published_at')} for k in ('close','preview') if p[k]}}
    return p,rows,result


def main():
    args=argparse.ArgumentParser(description=__doc__)
    for name in ('frozen','official-extension','research'):
        args.add_argument('--'+name,type=Path,required=True)
    args.add_argument('--apply',action='store_true')
    args=args.parse_args()
    path=ROOT/'data/ic_mo_strategy.json'; raw=path.read_bytes(); source=json.loads(raw)
    if source['rule_version']==iv.RULE_VERSION:
        assert all((ROOT/f).is_file() for f in (ARCHIVE,BEFORE,DATABASE,AUDIT))
        print('{"state":"already_upgraded"}'); return
    files=[x.read_bytes() for x in (args.frozen,args.official_extension,args.research)]
    frozen=json.loads(gzip.decompress(files[0])); extras=json.loads(files[1]); benchmark=json.loads(gzip.decompress(files[2]))['C95']
    at=dt.datetime.now(TZ).isoformat(timespec='seconds')
    packet,rows,result=migrate(source,frozen,extras,benchmark,at)
    result['input_sha256']={k:hashlib.sha256(v).hexdigest() for k,v in zip(('frozen','extension','research','before'),[*files,raw])}
    packet['history_refresh']['before_sha256']=result['input_sha256']['before']
    if args.apply:
        temp=(ROOT/DATABASE).with_suffix('.staging.sqlite3')
        if any((ROOT/f).exists() for f in (ARCHIVE,BEFORE,DATABASE,AUDIT)) or temp.exists():
            raise ValueError('archive output exists; inspect before rerun')
        shutil.copyfile(ROOT/source['history_refresh']['database'],temp)
        db=store.open_db(temp)
        try:
            store.register(db,iv.RULE_VERSION,at,{'cfg':engine.CFG,'grid':engine.GRID,'iv_gate':True,'rolling_no_rebuy':True,'execution':'same_close_proxy'},
                b'\n'.join((ROOT/f).read_bytes() for f in ('ic_mo_engine.py','ic_mo_iv.py','ic_mo_simulation.py','ic_mo_c95_upgrade.py')))
            store.snapshot(db,'published_packet','before-c95-upgrade',raw)
            for row in rows:
                store.put_row(db,iv.RULE_VERSION,row)
            db.commit()
            assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        finally:
            db.close()
        if path.read_bytes()!=raw:
            raise ValueError('publication packet changed concurrently')
        store.save_immutable(ROOT/BEFORE,raw)
        store.save_immutable(ROOT/ARCHIVE,store.canonical({'schema':store.SCHEMA,'rule_version':iv.RULE_VERSION,
             'strategy_code':iv.STRATEGY_CODE,'metrics':result['metrics'],'basis':'官方同日收盘代理','generated_at':at,'rows':rows}))
        temp.rename(ROOT/DATABASE)
        store.save_immutable(ROOT/AUDIT,store.canonical(result))
        update.write_json_atomic(path,packet,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    print(json.dumps({'state':'upgraded' if args.apply else 'verified',**result},ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
