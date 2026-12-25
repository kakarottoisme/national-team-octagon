#!/usr/bin/env python3
"""N6 near-month preference: rebuild same-close proxy history and migrate the packet once.

Rule: when no deeper-basis switch is available and the position sits in a farther month,
move back to the nearest eligible month if (a) its annualized discount leads the held
contract by at least 1pp with a 3% floor, or (b) both annualized discounts stay below 6%.
No cooldown. Everything else (A/B/C/D, 75% cover, 20% roll bridge, IV30, fees) is unchanged.

The history window is the same one the previous proxy used (2022-07-22 .. 2026-12-08).
The last five sessions are re-fetched from the official CFFEX close CSV and bound to the
frozen snapshot before them; the merged input must reproduce the published old-rule
terminal exactly, otherwise nothing is written.
"""
import argparse
import copy
import datetime as dt
import gzip
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

import ic_mo_engine as engine
import ic_mo_forward_watch as watch
import ic_mo_history as store
import ic_mo_iv as iv
import ic_mo_simulation as sim
import ic_mo_update as update
from ic_mo_fees import FEE_POLICY
from ic_mo_roll20_history import audit, metrics

ROOT = Path(__file__).resolve().parent
PREFIX = 'data/ic_mo_archive/'
INPUT = PREFIX + 'rolln6-inputs.json.gz'
INPUT_SHA = '3db5f9844198ad932bfc8a5d0847778bd6c5d5a97563e1e5cb5f318966113491'
SNAP_SHA = 'e3d701258132322f174a12acdff6d37410dd5012f219560ed8309e4adbc10e96'
BEFORE = PREFIX + 'before-rolln6-history.json'
HISTORY = PREFIX + 'rolln6-close-history.json'
DATABASE = PREFIX + 'rolln6-versions.sqlite3'
AUDIT = PREFIX + 'rolln6-history-verification.json'
FETCH_FROM = '2026-12-02'
FETCH_TO = '2026-12-08'
OLD_TERMINAL = 13693848.38
OLD_FEES = 106642.62
OLD_RULE = iv.D_PROTECTION_RULE_VERSION


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def frozen(path):
    raw = Path(path).read_bytes()
    if sha(raw) != INPUT_SHA:
        raise ValueError('unexpected frozen snapshot fingerprint')
    body = gzip.decompress(raw)
    if sha(body) != SNAP_SHA:
        raise ValueError('frozen snapshot body changed')
    snaps = json.loads(body)
    if len(snaps) != 1057 or snaps[0]['date'] != '2022-07-22' or snaps[-1]['date'] != '2026-12-01':
        raise ValueError('frozen snapshot coverage changed')
    return snaps


def extend(snaps):
    """Append the official close snapshots missing from the frozen input; record provenance."""
    index = update.index_series(update.fetch(update.legacy.INDEX_URL))
    index1000 = update.index_series(update.fetch(update.INDEX1000))
    dates = sorted(d for d in index1000 if FETCH_FROM <= d <= FETCH_TO)
    if dates != ['2026-12-02', '2026-12-03', '2026-12-04', '2026-12-07', '2026-12-08']:
        raise ValueError('unexpected extension sessions ' + ','.join(dates))
    rows = list(snaps)
    prior = rows[-1]
    sources = []
    for date in dates:
        history = [index[d] for d in sorted(index) if d <= date][-250:]
        ymd = date.replace('-', '')
        url = update.CSV_URL.format(ym=ymd[:6], dd=ymd[6:], ymd=ymd)
        raw, snap, meta = update.fetch_official_snapshot(url, date, index[date], index1000[date], math.fsum(history) / 250)
        snap['sources'] = [{'url': url, 'sha256': meta['sha256']}]
        for k, q in snap['options'].items():
            q['prior_volume'] = prior['options'].get(k, {}).get('volume', 0)
        snap['mo_iv_gate_enabled'] = True
        rows.append(snap)
        sources.append({'date': date, 'url': url, 'sha256': meta['sha256'], 'bytes': meta['bytes'], 'collected_at': meta['collected_at']})
        prior = snap
    return rows, sources


def start_state(snaps):
    """Same seed every version used: 4m cash, B leg from the prior 500 sessions of MA250."""
    day = snaps[0]['date']
    b = 0
    for item in snaps:
        if item['date'] >= day:
            break
    return {'date': (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat(), 'cash': 4e6, 'equity': 4e6,
            'cumf': 0., 'danchor': 0., 'b': b, 'c': 0, 'd': 0, 'peak': 4e6, 'cool': 0,
            'fprev': {}, 'futures': {}, 'options': {}, 'cinfo': {}, 'batches': {}}


def replay(snaps):
    state = start_state(snaps)
    rows = []
    before = None
    for snap in snaps:
        q = copy.deepcopy(snap)
        q.setdefault('mo_iv_gate_enabled', True)
        before = copy.deepcopy(state)
        state, trace = engine.step(state, q, q, q['date'], iv_gate=True, fee_policy=FEE_POLICY)
        state['batches'] = sim.fifo(before['batches'], [t | {'phase': 'backtest_close', 'asof': q['asof']} for t in trace['trades']])
        nom = sum(q['futures'][k]['close'] * n * 200 for k, n in state['futures'].items())
        val = sum((q['options'][k]['close'] if q['options'][k]['close'] and q['options'][k]['volume'] else q['options'][k]['settle']) * n * 100 for k, n in state['options'].items())
        delta = sum(abs(q['options'][k]['delta']) * q['index1000'] * n * 100 for k, n in state['options'].items())
        row = {k: copy.deepcopy(state[k]) for k in ('date', 'equity', 'cash', 'futures', 'options', 'batches', 'rolling_exits')}
        row.update({k: trace[k] for k in ('a', 'b', 'c', 'd', 'margin', 'free', 'trades', 'risk_reason', 'put', 'trade_fee_policy')})
        row.update(phase='backtest_close', basis='official_same_close_proxy', rule_version=iv.CURRENT_RULE_VERSION,
                   atm_iv=q['atm_iv'], option_value=val, coverage=delta / nom if nom else None,
                   protection_gap=max(0, nom * engine.CFG['put_cover'] - delta))
        if 'roll_transfer' in trace:
            row['roll_transfer'] = trace['roll_transfer']
        rows.append(row)
    return state, rows, before


def migrate(packet, raw, final, rows, snaps, at):
    if packet['rule_version'] != OLD_RULE:
        raise ValueError('unexpected live rule ' + packet['rule_version'])
    expected = {k: v for k, v in engine.CFG.items() if k not in ('near_adv', 'near_floor', 'near_low')}
    if packet['config'] != expected:
        raise ValueError('live configuration differs from the model outside the new near-month keys')
    book = packet['simulation']
    day = packet['latest']
    if book.get('pending') or book.get('reviewed_date') != day or book['state']['date'] != day:
        raise ValueError('requires a reviewed close without pending correction')
    start = dt.date.fromisoformat(day)
    today = dt.datetime.now(update.TZ).date()
    effective = update.next_session(max(start, today)).isoformat()
    if effective <= day:
        raise ValueError('transition must start on a later session than the last published close')
    p = copy.deepcopy(packet)
    old_watch = p.pop(watch.KEY, None)
    p['rule_version'] = iv.CURRENT_RULE_VERSION
    p['config'] = copy.deepcopy(engine.CFG)
    p['policy'].update(version=iv.CURRENT_RULE_VERSION, execution_effective_date=effective,
                       near_rule='无更深贴水可切时，若近月年化贴水较持仓高出至少1个百分点且不低于3%，或近月与持仓年化贴水都低于6%，切回最近月，不设冷却',
                       note='R7520 固定75%；滚动退出低于20%可提前接保；买10／卖20，旧约禁补买；新增近月择优')
    p['rolln6_transition'] = {'at': at, 'previous_rule': packet['rule_version'], 'previous_packet_sha256': sha(raw),
                              'effective_date': effective, 'history_rebuilt': True, 'history_path': HISTORY,
                              'old_path': packet['history_refresh']['path'], 'basis': 'same_close_proxy_rebuild'}
    p['simulation'] = dict(book, rule_version=iv.CURRENT_RULE_VERSION)
    p['generation'] = packet['generation'] + 1
    p['updated'] = at
    p['history_refresh'] = {'schema': store.SCHEMA, 'rule_version': iv.CURRENT_RULE_VERSION, 'start': rows[0]['date'],
                            'end': rows[-1]['date'], 'days': len(rows), 'path': HISTORY, 'database': DATABASE,
                            'basis': 'official_same_close_proxy', 'fee_policy': FEE_POLICY, 'generated_at': at,
                            'metrics': metrics(rows), 'terminal_state': copy.deepcopy(final),
                            'old_path': packet['history_refresh']['path'], 'old_metrics': packet['history_refresh']['metrics'],
                            'before_packet': BEFORE, 'before_sha256': sha(raw),
                            'note': '择约规则切换后按新规则重算的收盘代理历史；前向执行记录与尾盘建议保留原版本'}
    if not watch.initialize(p):
        raise ValueError('cannot seed the forward comparison on the new rule')
    if old_watch:
        p[watch.KEY]['prior_observation'] = old_watch
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    path = ROOT / 'data/ic_mo_strategy.json'
    raw = path.read_bytes()
    packet = json.loads(raw)
    snaps, sources = extend(frozen(ROOT / INPUT))

    saved = {k: engine.CFG[k] for k in ('near_adv', 'near_floor', 'near_low')}
    engine.CFG.update(near_adv=1e9, near_floor=1e9, near_low=-1)
    try:
        _, old_rows, _ = replay(snaps)
    finally:
        engine.CFG.update(saved)
    old = metrics(old_rows)
    if abs(old['terminal_equity'] - OLD_TERMINAL) > 0.01 or abs(old['fees'] - OLD_FEES) > 0.01:
        raise ValueError('merged input does not reproduce the published old-rule close proxy')
    final, rows, before = replay(snaps)
    checked = audit(start_state(snaps), rows, snaps)
    at = dt.datetime.now(update.TZ).isoformat(timespec='seconds')
    migrated = migrate(packet, raw, final, rows, snaps, at)
    result = {'rule_version': iv.CURRENT_RULE_VERSION, 'generated_at': at, 'input_sha256': INPUT_SHA,
              'snapshot_sha256': SNAP_SHA, 'extension_sources': sources,
              'old_rule_reproduced': {'terminal_equity': old['terminal_equity'], 'fees': old['fees'],
                                      'published_terminal': OLD_TERMINAL, 'published_fees': OLD_FEES},
              'verification': checked, 'metrics': migrated['history_refresh']['metrics'],
              'old_metrics': migrated['history_refresh']['old_metrics'], 'before_sha256': sha(raw),
              'terminal': {k: final[k] for k in ('date', 'cash', 'equity', 'futures', 'options')},
              'transition': migrated['rolln6_transition']}
    if args.apply:
        targets = [ROOT / x for x in (BEFORE, HISTORY, DATABASE, AUDIT)]
        if any(t.exists() for t in targets):
            raise ValueError('archive already exists; inspect before retrying')
        staging = ROOT / DATABASE.replace('.sqlite3', '.staging.sqlite3')
        if staging.exists():
            raise ValueError('database staging exists; inspect before retry')
        db = store.open_db(staging)
        code = b'\n'.join((ROOT / f).read_bytes() for f in ('ic_mo_engine.py', 'ic_mo_fees.py', 'ic_mo_iv.py', 'ic_mo_simulation.py', 'ic_mo_rolln6_history.py'))
        store.register(db, iv.CURRENT_RULE_VERSION, at, {'cfg': engine.CFG, 'grid': engine.GRID, 'iv_gate': True,
                                                        'near_rule': 'near_adv=1pp,floor=3pp,near_low=6pp,no_cooldown',
                                                        'fee_policy': FEE_POLICY, 'execution': 'same_close_proxy'}, code)
        store.snapshot(db, 'published_packet', 'before-rolln6-history', raw)
        for row in rows:
            store.put_row(db, iv.CURRENT_RULE_VERSION, row)
        db.commit()
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('SELECT count(*) FROM history WHERE version=?', (iv.CURRENT_RULE_VERSION,)).fetchone()[0] == len(rows)
        db.close()
        if path.read_bytes() != raw:
            raise ValueError('publication packet changed concurrently')
        staging.rename(ROOT / DATABASE)
        store.save_immutable(ROOT / BEFORE, raw)
        store.save_immutable(ROOT / HISTORY, store.canonical({'schema': store.SCHEMA, 'rule_version': iv.CURRENT_RULE_VERSION,
            'metrics': result['metrics'], 'basis': 'official_same_close_proxy', 'fee_policy': FEE_POLICY, 'generated_at': at, 'rows': rows}))
        store.save_immutable(ROOT / AUDIT, store.canonical(result))
        update.write_json_atomic(path, migrated, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    print(json.dumps({k: result[k] for k in ('rule_version', 'old_rule_reproduced', 'metrics', 'verification', 'transition')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
