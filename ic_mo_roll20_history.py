#!/usr/bin/env python3
"""Rebuild same-close proxy history using the release rules; never replay forward fills."""
import argparse
import copy
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from decimal import Decimal, ROUND_HALF_UP

import ic_mo_engine as engine
from ic_mo_fees import FEE_POLICY
import ic_mo_forward_watch as watch
import ic_mo_history as store
from ic_mo_history_refresh import metrics
from ic_mo_iv import RULE_VERSION
import ic_mo_simulation as sim
import ic_mo_update as update

ROOT = Path(__file__).resolve().parent
PREFIX = 'data/ic_mo_archive/'
HISTORY = PREFIX + 'roll20-close-history.json'
BEFORE = PREFIX + 'before-roll20-history.json'
DATABASE = PREFIX + 'roll20-versions.sqlite3'
AUDIT = PREFIX + 'roll20-history-verification.json'
FROZEN_HASH = '1846cde67a342e1463d78309ea01bc541fdc742303b630432d8a918f6a9e45b1'
OFFICIAL_REVISIONS = (
    '157ad28', '028bef6', '196c24d',
)
VARIANT = {'fee_policy': FEE_POLICY}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def inputs(raw):
    if sha(raw) != FROZEN_HASH:
        raise ValueError('unexpected frozen source fingerprint')
    frozen = json.loads(gzip.decompress(raw))
    snaps = frozen['snapshots']
    old = json.loads((ROOT / (PREFIX + 'c95-close-history.json')).read_bytes())
    refs = json.loads((ROOT / (PREFIX + 'c95-verification.json')).read_bytes())['extension_sources']
    if len(refs) != len(OFFICIAL_REVISIONS):
        raise ValueError('missing official extension manifest')
    for rev, ref in zip(OFFICIAL_REVISIONS, refs):
        packet = json.loads(subprocess.check_output(['git', 'show', rev + ':data/ic_mo_strategy.json'], cwd=ROOT))
        snap = packet['previous_signal']
        if {'date': snap['date'], **snap['sources'][0]} != ref:
            raise ValueError('official extension source fingerprint mismatch')
        update.bind_prior_volume(snap, snaps[-1])
        for q in snap['options'].values():
            if q['prior_volume'] is None:
                q['prior_volume'] = 0
        snaps.append(snap)
    dates = [q['date'] for q in snaps]
    if dates != [r['date'] for r in old['rows']] or dates != sorted(set(dates)):
        raise ValueError('incomplete or unordered historical coverage')
    if any(q['delta_kind'] != 'official' or q['asof'] != q['date'] + 'T15:00:00+08:00' for q in snaps):
        raise ValueError('not a same-day official closing snapshot')
    for q in snaps:
        q['mo_iv_gate_enabled'] = True
    return frozen['initial'], snaps, refs


def replay(initial, snaps):
    state = copy.deepcopy(initial)
    rows = []
    for q in snaps:
        before = state
        state, trace = engine.step(state, q, q, q['date'], iv_gate=True, **VARIANT)
        state['batches'] = sim.fifo(before['batches'], [t | {'phase': 'backtest_close', 'asof': q['asof']} for t in trace['trades']])
        nom = sum(q['futures'][k]['close'] * n * 200 for k, n in state['futures'].items())
        val = sum((q['options'][k]['close'] if q['options'][k]['close'] and q['options'][k]['volume'] else q['options'][k]['settle']) * n * 100 for k, n in state['options'].items())
        delta = sum(abs(q['options'][k]['delta']) * q['index1000'] * n * 100 for k, n in state['options'].items())
        row = {k: copy.deepcopy(state[k]) for k in ('date', 'equity', 'cash', 'futures', 'options', 'batches', 'rolling_exits')}
        row.update({k: trace[k] for k in ('a', 'b', 'c', 'd', 'margin', 'free', 'trades', 'risk_reason', 'put', 'trade_fee_policy')})
        row.update(phase='backtest_close', basis='official_same_close_proxy', rule_version=RULE_VERSION,
                   atm_iv=q['atm_iv'], option_value=val, coverage=delta/nom if nom else None,
                   protection_gap=max(0, nom * engine.CFG['put_cover'] - delta))
        if 'roll_transfer' in trace:
            row['roll_transfer'] = trace['roll_transfer']
        rows.append(row)
    return state, rows, before


def audit(initial, rows, snaps):
    """Independent accounting and rolling-bound check, not a second engine run."""
    cash = initial['cash']; futures = {}; options = {}; prev = {}; lots = {}; exits = set()
    assert len(rows) == len(snaps)
    count = transfer_days = 0
    for r, q in zip(rows, snaps):
        assert r['date'] == q['date']
        cash += sum(n*(q['futures'][k]['close']-prev[k])*200 for k,n in futures.items())
        exits.update(k for k in options if q['options'][k]['days'] <= engine.CFG['put_roll'])
        used = {}; opened = {}; sold = {}; bought = 0; closed = 0
        for t in r['trades']:
            k, n, tag = t['code'], t['quantity'], t['tag']
            is_put = t['asset'] == 'option'; expiry = tag == 'expiry_cash'
            quote = q['options' if is_put else 'futures'][k]
            px = quote['settle' if expiry else 'close']
            assert t['date'] == r['date'] and t['price'] == px
            if is_put:
                fee = (2 if expiry else 15) * abs(n)
                cash -= n*px*100
                if not expiry:
                    used[k] = used.get(k, 0) + abs(n)
                    bought += max(n, 0); closed += max(-n, 0)
                if n > 0:
                    assert k not in exits and 0 < q['atm_iv']['value'] < .30
                    if tag == 'put_roll_transfer':
                        nominal = sum(q['futures'][code]['close']*size*200 for code,size in futures.items())
                        delta = lambda book: sum(size*abs(q['options'][code]['delta'])*q['index1000']*100 for code,size in book.items())
                        assert nominal > 0 and any(code in exits for code in options) and sold and k not in exits
                        assert len(set(options)|{k}) <= 2 and delta(options)/nominal < .20
                        assert delta({k:n}) <= min(.20*nominal - delta(options), delta(sold)) + 1e-7
                        assert r['roll_transfer']['code'] == k and r['roll_transfer']['filled'] == n
                        transfer_days += 1
                if n < 0 and tag == 'put_roll_or_flat' and k in exits:
                    sold[k] = sold.get(k, 0) - n
            else:
                today = min(max(0, -n), opened.get(k, 0))
                fee = (Decimal(str(px))*200*((abs(n)-today)*Decimal('.000023') + today*Decimal('.00023'))).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
                fee = float(fee); opened[k] = max(0, opened.get(k, 0) + n)
            assert fee == t['fee']
            cash -= fee
            book = options if is_put else futures
            book[k] = book.get(k, 0) + n
            assert book[k] >= 0
            if book[k] == 0:
                del book[k]
            fifo = lots.setdefault(k, [])
            if n > 0:
                fifo.append([r['date'], n, px])
            else:
                left = -n
                while left:
                    taken = min(left, fifo[0][1]); left -= taken; fifo[0][1] -= taken
                    if not fifo[0][1]:
                        fifo.pop(0)
            if not fifo:
                del lots[k]
            count += 1
        assert bought <= 10 and closed <= 20
        assert all(n <= int(min(q['options'][k]['prior_volume'], q['options'][k]['volume'])*.01) for k,n in used.items())
        assert futures == r['futures'] and options == r['options']
        assert lots == {k: [[b['date'], b['qty'], b['price']] for b in cost] for k,cost in r['batches'].items()}
        val = sum((q['options'][k]['close'] if q['options'][k]['close'] and q['options'][k]['volume'] else q['options'][k]['settle'])*n*100 for k,n in options.items())
        assert abs(cash-r['cash']) < 1e-5 and abs(cash+val-r['equity']) < 1e-5 and val == r['option_value']
        prev = {k:q['futures'][k]['close'] for k in futures}
    return {'days': len(rows), 'trades': count, 'early_roll_fills': transfer_days, 'verified': 'prices, cash, fees, FIFO, IV, capacity and early rollover bounds'}


def migrate(source, raw, final, rows, before, snaps, at):
    p = copy.deepcopy(source)
    book = p['simulation']; watch_old = p.pop(watch.KEY)
    day = snaps[-1]['date']; close_snap = snaps[-1]; old_meta = p['history_refresh']
    guard = (p['rule_version'] == RULE_VERSION and p['config'] == engine.CFG
             and old_meta['end'] == day and p['latest'] == day == p['state']['date'] == book['state']['date'] == book['reviewed_date']
             and book['asof'] == close_snap['asof'] == p['previous_signal']['asof']
             and close_snap['sources'][0] == p['previous_signal']['sources'][0]
             and not book.get('pending') and not p['history_live'] and not watch_old['days']
             and book['events'] and all(x['phase'] == 'history_rebase' and not x['trades'] and x['date'] == day for x in book['events'])
             and p['policy']['execution_effective_date'] == update.next_session(dt.date.fromisoformat(day)).isoformat())
    if not guard:
        raise ValueError('active forward account changed; no authority to replace executions or pending calibration')
    p.update(state=copy.deepcopy(final), previous_signal=close_snap, generation=p['generation']+1, updated=at,
             basis='官方同日收盘代理历史；其后为有效尾盘快照模拟执行', signal_history=[],
             history=[{'date': r['date'], 'trades': r['trades'], 'rule_version': RULE_VERSION} for r in rows[-90:]])
    for phase in ('close', 'preview'):
        previous = source[phase]
        snap = close_snap if phase == 'close' else copy.deepcopy(previous['snapshot'])
        if snap['date'] != day:
            raise ValueError('would replace a different signal day')
        if phase == 'preview':
            update.bind_prior_volume(snap, snaps[-2]); snap['mo_iv_gate_enabled'] = True
        state, rec = sim.record(before, snap, phase, VARIANT)
        if phase == 'close':
            assert state['futures'] == final['futures'] and state['options'] == final['options'] and abs(state['equity'] - final['equity']) < 1e-5
            rec['review'] = {'execution': 'rebase_close_reference_only', 'correction_next_open': False, 'preview_available': False}
        rec.update(published_at=at, expected=update.holdings(before, snap), basis='historical_' + phase + '_recalculation',
                   order_note='原行情重算，仅供参考，不重复执行')
        sim.preserve_signal_time(rec, previous, at)
        if not rec['display_published_at']:
            raise ValueError('cannot preserve exact original signal time')
        p[phase] = rec
        sim.archive(p, rec, phase)
    book.update(origin='roll20_history_terminal', origin_asof=close_snap['asof'], rebased_at=at, asof=close_snap['asof'],
                snapshot=close_snap, state=copy.deepcopy(final), before_day={'date': day, 'state': copy.deepcopy(before)},
                holdings=update.holdings(final, close_snap), events=[{'date': day, 'asof': close_snap['asof'],
                    'phase': 'history_rebase', 'trades': [], 'equity': final['equity']}])
    p['history_refresh'] = {'schema': store.SCHEMA, 'rule_version': RULE_VERSION, 'start': rows[0]['date'], 'end': day,
        'days': len(rows), 'path': HISTORY, 'basis': 'official_same_close_proxy', 'fee_policy': FEE_POLICY,
        'generated_at': at, 'metrics': metrics(rows), 'terminal_state': copy.deepcopy(final), 'database': DATABASE,
        'old_path': old_meta['path'], 'old_metrics': old_meta['metrics'], 'before_packet': BEFORE, 'before_sha256': sha(raw)}
    p['forward_rebase'] = {'date': day, 'at': at, 'rule_version': RULE_VERSION, 'old_packet': BEFORE,
        'basis': 'historical_close_proxy_to_forward', 'note': '历史末态承接；未重放尾盘或生成次日校准'}
    if not watch.initialize(p):
        raise ValueError('cannot initialize forward comparison on new history terminal')
    p[watch.KEY]['prior_observation'] = watch_old['prior_observation']
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frozen', required=True, type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    path = ROOT / 'data/ic_mo_strategy.json'; raw = path.read_bytes(); source = json.loads(raw)
    initial, snaps, refs = inputs(args.frozen.read_bytes())
    final, rows, before = replay(initial, snaps)
    checked = audit(initial, rows, snaps)
    at = dt.datetime.now(update.TZ).isoformat(timespec='seconds')
    packet = migrate(source, raw, final, rows, before, snaps, at)
    result = {'rule_version': RULE_VERSION, 'generated_at': at, 'input_sha256': FROZEN_HASH, 'extension_sources': refs,
              'verification': checked, 'metrics': packet['history_refresh']['metrics'], 'before_sha256': sha(raw),
              'terminal': {k: final[k] for k in ('date','cash','equity','futures','options')},
              'signals': {k: {f: packet[k][f] for f in ('reference_time', 'display_published_at', 'ic_target', 'mo_target')} for k in ('close','preview')}}
    if args.apply:
        paths = [ROOT / x for x in (BEFORE, HISTORY, DATABASE, AUDIT)]
        if any(p.exists() for p in paths) or path.read_bytes() != raw:
            raise ValueError('archive exists or source packet changed')
        staging = paths[2].with_suffix('.staging.sqlite3')
        if staging.exists():
            raise ValueError('database staging exists; inspect before retry')
        shutil.copyfile(ROOT / source['history_refresh']['database'], staging)
        with store.open_db(staging) as db:
            code = b'\n'.join((ROOT / f).read_bytes() for f in ('ic_mo_engine.py','ic_mo_fees.py','ic_mo_iv.py','ic_mo_simulation.py','ic_mo_roll20_history.py'))
            store.register(db, RULE_VERSION, at, {'cfg':engine.CFG,'grid':engine.GRID,'iv_gate':True,'gross_cap_force_reduce':False,
                                                 'fee_policy':FEE_POLICY,'execution':'same_close_proxy'}, code)
            store.snapshot(db, 'published_packet', 'before-roll20-history', raw)
            for row in rows:
                store.put_row(db, RULE_VERSION, row)
            db.commit()
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert db.execute('SELECT count(*) FROM history WHERE version=?', (RULE_VERSION,)).fetchone()[0] == len(rows)
        db.close()
        if path.read_bytes() != raw:
            raise ValueError('publication packet changed concurrently')
        staging.rename(paths[2])
        store.save_immutable(paths[0], raw)
        store.save_immutable(paths[1], store.canonical({'schema':store.SCHEMA, 'rule_version':RULE_VERSION,
            'metrics':result['metrics'], 'basis':'official_same_close_proxy', 'fee_policy':FEE_POLICY, 'generated_at':at, 'rows':rows}))
        store.save_immutable(paths[3], store.canonical(result))
        update.write_json_atomic(path, packet, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
