#!/usr/bin/env python3
"""Release B01 from verified same-close inputs; no market collection or new trades."""
import argparse
import copy
import datetime as dt
import gzip
import hashlib
import json
import os
import shutil
from pathlib import Path

import ic_mo_capacity_upgrade as old
import ic_mo_engine as engine
import ic_mo_forward_watch as watch
import ic_mo_history as store
import ic_mo_history_refresh as hist
import ic_mo_iv as iv
import ic_mo_simulation as sim
import ic_mo_update as update
from market_calendar import TZ

ROOT = Path(__file__).resolve().parent
VERSION = '45d-otm5-delta75-Atail2-IV30-B10S20-RX'
CAPS = (10, 20)
PREFIX = 'data/ic_mo_archive/'
ARCHIVE = PREFIX + 'b10s20-rx-close-history.json'
BEFORE = PREFIX + 'before-b10s20-rx-upgrade.json'
DATABASE = PREFIX + 'b10s20-rx-versions.sqlite3'
AUDIT = PREFIX + 'b10s20-rx-verification.json'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def reference_check(rows, benchmark):
    assert len(rows) == len(benchmark)
    direct = {'date': 'date', 'futures': 'f', 'options': 'o', 'trades': 'tr'}
    numeric = {'equity': 'e', 'cash': 'cash', 'margin': 'margin', 'coverage': 'cover'}
    for r, b in zip(rows, benchmark):
        for k, v in direct.items():
            assert r[k] == b[v], (r['date'], k)
        for k, v in numeric.items():
            lhs, rhs = r[k], b[v]
            if k == 'coverage' and lhs is None and rhs == 0:
                continue
            assert lhs == rhs or (lhs is not None and rhs is not None and abs(lhs - rhs) < 1e-5), (r['date'], k, lhs, rhs)


def cutover(source, frozen, benchmark, at):
    p = copy.deepcopy(source)
    assert p['rule_version'] == old.VERSION and iv.RULE_VERSION == VERSION
    assert engine.CFG == dict(p['config'], day_buy_lots=10, day_sell_lots=20), 'strategy diff exceeds quotas'
    saved = p['previous_signal']
    day = saved['date']
    assert (p['latest'], p['state']['date'], p['simulation']['reviewed_date'], p['simulation']['state']['date']) == (day,) * 4
    assert p['simulation']['asof'] == saved['asof'] and not p['simulation']['pending']
    snaps = frozen['snapshots']
    snap = snaps[-1]
    assert snap['delta_kind'] == 'official' and len(snaps) > 1
    assert all(snap[k] == saved[k] for k in ('date', 'asof', 'futures', 'ma250', 'index500', 'index1000', 'atm_iv'))
    assert {k: {x: y for x, y in q.items() if x != 'prior_volume'} for k, q in snap['options'].items()} == saved['options']
    assert snap['sources'][0]['sha256'] == saved['sources'][0]['sha256']
    previous_config = p['history_refresh']
    state, rows = old.replay(snaps, frozen['initial'], version=VERSION, day_caps=CAPS)
    reference_check(rows, benchmark)
    audit = old.audit(rows, snaps, day_caps=CAPS)
    # Reuse the saved official snapshot, enriching it with verified preceding-session volumes.
    close_snap = update.bind_prior_volume(copy.deepcopy(saved), snaps[-2])
    # Frozen research encodes a newly listed contract's absent prior day as 0;
    # live provenance encodes it as None. Both imply zero active capacity.
    for k, q in snap['options'].items():
        bound = close_snap['options'][k]['prior_volume']
        assert bound == q['prior_volume'] or (bound is None and q['prior_volume'] == 0 and k not in snaps[-2]['options']), k
    close_snap['mo_iv_gate_enabled'] = True
    marked, _ = sim.mark(state, close_snap)
    assert abs(marked['equity'] - state['equity']) < 1e-5
    after, close = sim.record(state, close_snap, 'close')
    assert not close['trades'] and after['futures'] == state['futures'] and after['options'] == state['options'], 'unexpected cutover trade/correction'
    close.update(published_at=at, expected=update.holdings(state, close_snap),
                 review={'execution':'rebase_close_reference_only','correction_next_open':False,'preview_available':False},
                 order_note='历史末态衔接非当天交易；下一个有效尾盘执行，收盘复核')
    sim.preserve_signal_time(close, p['close'], at)
    assert close['display_published_at']
    preview = None
    old_preview = p.get('preview')
    if old_preview and old_preview['snapshot']['date'] == day:
        # Do not execute the old preview again. Only carry a read-only B01 view
        # when the stored snapshot and both rules agree there were no trades.
        before, _ = old.replay(snaps[:-1], frozen['initial'], version=VERSION, day_caps=CAPS)
        quote = update.bind_prior_volume(copy.deepcopy(old_preview['snapshot']), snaps[-2])
        quote['mo_iv_gate_enabled'] = True
        _, preview = sim.record(before, quote, 'preview')
        assert not old_preview['trades'] and not preview['trades'] and not preview['attempts'], 'saved preview has changed decisions; no safe display-only rebase'
        preview.update(published_at=at, expected=update.holdings(before, quote),
                       order_note='保留原预判的参考与建议时刻，不重复执行')
        sim.preserve_signal_time(preview, old_preview, at)
        assert preview['display_published_at']
    p.update(rule_version=VERSION, config=copy.deepcopy(engine.CFG), state=copy.deepcopy(state), latest=day,
             basis='2022-07-22起400万元；B01买10／卖20官方同日收盘历史与后续尾盘执行账本',
             previous_signal=close_snap, close=close, preview=preview, updated=at,
             history=[{'date':r['date'],'trades':r['trades'],'rule_version':VERSION} for r in rows[-90:]],
             signal_history=[], history_live=[], generation=p['generation'] + 1)
    p['simulation'] = {'version':sim.VERSION,'origin':'b10s20_rx_history_terminal','origin_asof':close_snap['asof'],
                       'rebased_at':at,'rule_version':VERSION,'state':copy.deepcopy(state),
                       'events':[{'date':day,'asof':close_snap['asof'],'phase':'history_rebase','trades':[],
                                  'equity':state['equity'],'note':'历史末态衔接，非当天交易'}],
                       'before_day':{'date':day,'state':copy.deepcopy(state)},
                       'preview_executed':source['simulation']['preview_executed'],'reviewed_date':day,
                       'pending':None,'asof':close_snap['asof'],'snapshot':close_snap,'holdings':close['expected']}
    p['policy'] = {**p['policy'],'version':VERSION,'execution_effective_date':update.next_session(dt.date.fromisoformat(day)).isoformat(),
                   'authorized_at':at,'day_buy_lots':10,'day_sell_lots':20,'reference':close_snap['atm_iv'],
                   'note':'B01：每日买入10张、卖出20张分别累计；滚动退出旧约不得补买'}
    metrics = hist.metrics(rows)
    p['history_refresh'] = {'schema':store.SCHEMA,'rule_version':VERSION,'start':rows[0]['date'],'end':day,
                            'days':len(rows),'path':ARCHIVE,'old_path':previous_config['path'],
                            'database':DATABASE,'before_packet':BEFORE,'basis':'official_same_close_proxy',
                            'generated_at':at,'metrics':metrics,'old_metrics':previous_config['metrics'],
                            'terminal_state':copy.deepcopy(state)}
    p['forward_rebase'] = {'date':day,'at':at,'rule_version':VERSION,'basis':'historical_close_proxy_to_forward',
                           'old_packet':BEFORE,'note':'旧包原样留存；新版回测完整末态衔接不计交易'}
    p['capacity_upgrade'] = {'rule_version':VERSION,'old_rule_version':old.VERSION,'at':at,'old_packet':BEFORE,
                             'old_history_path':previous_config['path'],'old_database':previous_config['database'],
                             'effective_date':p['policy']['execution_effective_date']}
    if preview:
        sim.archive(p, preview, 'preview')
    sim.archive(p, close, 'close')
    # Preserve the old experiment intact in BEFORE; the new observation uses
    # the same combinations, a common B01 seed and a new production control.
    previous_watch = p.pop(watch.KEY)
    assert previous_watch['version'] == watch.LEGACY_VERSION and previous_watch['rule_version'] == old.VERSION
    assert watch.initialize(p)
    p[watch.KEY]['prior_observation'] = {'path':BEFORE,'version':previous_watch['version'],
                                        'seed_sha256':previous_watch['seed']['sha256'],
                                        'valid_days':previous_watch['valid_days'],'decision_days':previous_watch['decision_days']}
    return p, rows, audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frozen', required=True, type=Path)
    parser.add_argument('--benchmark', required=True, type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    target = ROOT/'data/ic_mo_strategy.json'
    raw = target.read_bytes()
    source = json.loads(raw)
    if source.get('rule_version') == VERSION:
        assert all((ROOT/path).is_file() for path in (ARCHIVE, BEFORE, DATABASE, AUDIT))
        print('{"state":"already_upgraded"}')
        return
    frozen_raw, ref_raw = args.frozen.read_bytes(), args.benchmark.read_bytes()
    frozen = json.loads(gzip.decompress(frozen_raw))
    benchmark = json.loads(gzip.decompress(ref_raw))['main']['B01']
    at = dt.datetime.now(TZ).isoformat(timespec='seconds')
    p, rows, audit = cutover(source, frozen, benchmark, at)
    p['history_refresh']['before_sha256'] = sha(raw)
    result = {'rule_version':VERSION,'comparison':'B01 same-day official close',
              'input_sha256':{'frozen':sha(frozen_raw),'benchmark':sha(ref_raw),'before':sha(raw)},
              'parity_days':len(rows),'audit':audit,'metrics':p['history_refresh']['metrics'],
              'terminal':{k:p['state'][k] for k in ('date','equity','cash','futures','options')},
              'previous_signal_times':{k:p[k]['display_published_at'] for k in ('close','preview') if p[k]},
              'effective_date':p['policy']['execution_effective_date']}
    if args.apply:
        outputs = [ROOT/path for path in (ARCHIVE, BEFORE, DATABASE, AUDIT)]
        temp = (ROOT/DATABASE).with_suffix('.staging.sqlite3')
        if any(path.exists() for path in (*outputs, temp)) or target.read_bytes() != raw:
            raise ValueError('archive or packet changed; inspect before applying')
        shutil.copyfile(ROOT/source['history_refresh']['database'], temp)
        db = store.open_db(temp)
        try:
            store.register(db, VERSION, at, {'cfg':engine.CFG,'grid':engine.GRID,'iv_gate':True,
                'rolling_no_rebuy':True,'execution':'same_close_proxy'}, b'\n'.join((ROOT/f).read_bytes() for f in
                ('ic_mo_engine.py','ic_mo_iv.py','ic_mo_simulation.py','ic_mo_b01_upgrade.py')))
            store.snapshot(db, 'published_packet', 'before-b10s20-rx-upgrade', raw)
            for row in rows:
                store.put_row(db, VERSION, row)
            db.commit()
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        finally:
            db.close()
        if target.read_bytes() != raw:
            raise ValueError('concurrent packet change; do not replace')
        store.save_immutable(ROOT/BEFORE, raw)
        store.save_immutable(ROOT/ARCHIVE, store.canonical({'schema':store.SCHEMA,'rule_version':VERSION,
            'metrics':result['metrics'],'basis':'官方同日收盘代理','generated_at':at,'rows':rows}))
        os.replace(temp, ROOT/DATABASE)
        store.save_immutable(ROOT/AUDIT, store.canonical(result))
        update.write_json_atomic(target, p, ensure_ascii=False, separators=(',',':'), allow_nan=False)
    print(json.dumps({'state':'upgraded' if args.apply else 'verified', **result}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
