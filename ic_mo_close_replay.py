#!/usr/bin/env python3
"""One-time, offline repair of the old forward ledger using saved official closes."""
import argparse
import copy
import datetime as dt
import hashlib
import json
import math
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import ic_mo_coordinator as coordinator
import ic_mo_history as history
import ic_mo_simulation as simulation
import ic_mo_update as update
from ic_mo_engine import CFG, contract_capacity
from ic_mo_fees import book_ic_fill, fee_variant, ic_opened_today, trade_fee
from ic_mo_iv import RULE_VERSION

ROOT = Path(__file__).resolve().parent
PACK = 'data/ic_mo_strategy.json'
AUDIT = 'data/ic_mo_archive/same-close-forward-replay.json'
OLD_BASIS = 'saved_tail_execution_then_close_mark'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def check_ledger(before, after, snap, fills, day):
    """Reconcile the resulting account from each individual fill, independently of step()."""
    futures, options = before['futures'].copy(), before['options'].copy()
    batches = {k: [[b['qty'], b['price'], b['date']] for b in v] for k, v in before['batches'].items()}
    pnl = sum(n * (snap['futures'][k]['close'] - before['fprev'][k]) * 200 for k, n in futures.items())
    cash = before['cash'] + pnl
    opened = ic_opened_today(before, day)
    used = defaultdict(int)
    buy = sell = 0
    for t in fills:
        k, n = t['code'], t['quantity']
        put, expiry = t['asset'] == 'option', t['tag'] == 'expiry_cash'
        q = snap['options' if put else 'futures'][k]
        px = q['settle' if expiry else 'close']
        require(t['date'] == day and t['asof'] == snap['asof'] and t['price'] == px, 'wrong date or fill price')
        fee = abs(n) * 2 if expiry else trade_fee(t['asset'], k, n, px, opened, **fee_variant(day))
        require(t['fee'] == fee, 'wrong transaction fee')
        if put:
            cash -= n * px * 100
            if not expiry:
                used[k] += abs(n)
                buy += max(n, 0)
                sell += max(-n, 0)
        else:
            book_ic_fill(opened, k, n)
        cash -= fee
        book = options if put else futures
        balance = book.get(k, 0) + n
        require(balance >= 0, 'negative position')
        if balance:
            book[k] = balance
        else:
            book.pop(k, None)
        lots = batches.setdefault(k, [])
        if n > 0:
            lots.append([n, px, day])
        else:
            left = -n
            while left:
                count = min(left, lots[0][0]); left -= count; lots[0][0] -= count
                if not lots[0][0]:
                    lots.pop(0)
        if not lots:
            del batches[k]
    require(buy <= CFG['day_buy_lots'] and sell <= CFG['day_sell_lots'], 'MO daily capacity exceeded')
    require(all(n <= contract_capacity(snap['options'][k]['volume'], snap['options'][k]['prior_volume']) for k, n in used.items()), 'MO contract capacity exceeded')
    value = 0.0
    for k, n in options.items():
        q = snap['options'][k]
        value += n * (q['close'] if q['close'] and q['volume'] else q['settle']) * 100
    require(after['futures'] == futures and after['options'] == options, 'position reconciliation failed')
    require(after['date'] == day and after['fprev'] == {k: snap['futures'][k]['close'] for k in futures}, 'closing marks mismatch')
    require(batches == {k: [[b['qty'], b['price'], b['date']] for b in v] for k, v in after['batches'].items()}, 'FIFO reconciliation failed')
    require(math.isclose(after['cash'], cash, rel_tol=0, abs_tol=1e-6) and math.isclose(after['equity'], cash + value, rel_tol=0, abs_tol=1e-6), 'cash/equity reconciliation failed')


def replay(p, sealed, at):
    require(p['rule_version'] == p['policy']['version'] == sealed['rule_version'] == RULE_VERSION and p['config'] == CFG, 'unexpected rule or configuration')
    h, old = p['history_refresh'], p['simulation']
    seed = h['terminal_state']; start = h['end']; end = p['latest']
    require(not p.get('same_close_replay') and not old.get('accounting'), 'already migrated or new accounting active')
    require(old['reviewed_date'] == old['state']['date'] == end == p['state']['date'] and p['close']['snapshot'] == p['previous_signal'], 'unreviewed or mismatched production state')
    require(p['preview']['snapshot']['date'] <= end, 'active preview would be changed')
    require(len(sealed['rows']) == h['days'] and sealed['metrics'] == h['metrics'] and sealed['basis'] == 'official_same_close_proxy', 'unexpected sealed history')
    last = sealed['rows'][-1]
    for k in ('date', 'futures', 'options', 'batches', 'cash', 'equity'):
        require(last[k] == seed[k], 'sealed ending state mismatch: ' + k)
    require(last['date'] == start, 'unexpected anchor day')
    days = []
    day = dt.date.fromisoformat(start)
    while day.isoformat() < end:
        day = update.next_session(day)
        days.append(day.isoformat())
    require(days and days[-1] == end, 'incomplete date range')
    require([(r['date'], r['basis']) for r in p['history_live']] == [(d, OLD_BASIS) for d in days], 'unexpected forward coverage or accounting')
    events_before = [copy.deepcopy(e) for e in old['events'] if e['date'] <= start]
    require(events_before and max(e['date'] for e in events_before) == start, 'main account anchor event missing')
    records = {r['snapshot_meta']['date']: r for r in p['signal_history'] if r['phase'] == 'close' and r['snapshot_meta']['date'] >= start}
    require(set(records) == {start, *days}, 'saved official close missing')
    verify_official(records[start]['snapshot'], start)
    result = copy.deepcopy(p)
    s = result['simulation']
    s.update(state=copy.deepcopy(seed), events=events_before, reviewed_date=start, pending=None,
             accounting=simulation.CLOSE_LEDGER, accounting_anchor=start, preview_executed=None,
             snapshot=copy.deepcopy(records[start]['snapshot']), asof=records[start]['snapshot']['asof'])
    for k in ('unfilled_open', 'open_attempt_day', 'correction_status', 'preview_saved'):
        s.pop(k, None)
    result['history_live'] = []
    summary = []
    prev = records[start]['snapshot']; rebuilt = {}
    for d, old_row in zip(days, p['history_live']):
        prior = records[d]; snap = copy.deepcopy(prior['snapshot']); verify_official(snap, d)
        check = update.bind_prior_volume(copy.deepcopy(snap), prev)
        require(check == snap, 'previous session volume does not match: ' + d)
        before = s['state']
        require(simulation.book_close(result, snap, update.holdings, at, fee_variant(d)), 'close not saved')
        r = result['close']
        simulation.preserve_signal_time(r, prior, at)
        require(r['display_published_at'] is not None, 'original signal time unverified: ' + d)
        # Preserve factual publication time so no consumer treats backfill as a new signal.
        r['published_at'] = prior['published_at']
        simulation.archive(result, r, 'close')
        rebuilt[d] = result['signal_history'][-1]
        result['latest'] = d
        require(coordinator.ready(result, 'close', d), 'close package not ready: ' + d)
        history.append_live(result, snap)
        check_ledger(before, s['state'], snap, r['trades'], d)
        require(result['history_live'][-1]['trades'] == r['trades'], 'history fills mismatch')
        summary.append({'date': d, 'source': snap['sources'][0], 'signal_time': r['display_published_at'],
                        'before_equity': old_row['equity'], 'equity': s['state']['equity'],
                        'ic': r['ic_target'], 'mo': r['mo_target'], 'trades': r['trades']})
        prev = snap
    result['signal_history'] = [rebuilt.get(r['snapshot_meta']['date'], r) if r['phase'] == 'close' else r for r in p['signal_history']]
    # The last real preview remains the issued advice, not a reconstructed fill.
    old_preview = result['preview']['snapshot']['date']
    require(old.get('preview_executed') == old_preview, 'preview provenance mismatch')
    s['preview_saved'] = old_preview
    require(coordinator.ready(result, 'preview', old_preview), 'saved preview failed age/date checks')
    result.update(basis='官方同日收盘代理历史；主模拟按官方收盘价记账', generation=p['generation']+1, updated=at)
    for k in ('preview','forward_watch','history_refresh','state','history','policy','previous_signal','index_history'):
        require(result[k] == p[k], 'out of scope data changed: ' + k)
    return result, summary


def verify_official(s, d):
    ymd = d.replace('-', '')
    require(s['date'] == d and s['asof'] == d+'T15:00:00+08:00' and s['delta_kind'] == 'official', 'wrong official snapshot date: ' + d)
    urls = [x['url'] for x in s['sources']]
    expected = [update.CSV_URL.format(ym=ymd[:6], dd=ymd[6:], ymd=ymd), update.legacy.INDEX_URL, update.INDEX1000]
    require(urls == expected and all(re.fullmatch('[0-9a-f]{64}', x.get('sha256','')) for x in s['sources']), 'invalid price provenance: ' + d)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    path = ROOT / PACK; raw = path.read_bytes(); p = json.loads(raw)
    old_rev = subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip()
    require(subprocess.check_output(['git','show',f'{old_rev}:{PACK}'],cwd=ROOT) == raw, 'source not identical to checked-in publication')
    sealed_raw = (ROOT / p['history_refresh']['path']).read_bytes()
    at = dt.datetime.now(update.TZ).isoformat(timespec='seconds')
    result, rows = replay(p, json.loads(sealed_raw), at)
    audit = dict(method=simulation.CLOSE_LEDGER, anchor=p['history_refresh']['end'], range=[rows[0]['date'], rows[-1]['date']],
                 source_commit=old_rev, source_sha256=sha(raw), sealed_sha256=sha(sealed_raw), generated_at=at, rows=rows)
    result['same_close_replay'] = {k:v for k,v in audit.items() if k != 'rows'} | {'audit': AUDIT}
    if args.apply:
        require(not (ROOT/AUDIT).exists() and path.read_bytes() == raw, 'archive exists or source changed')
        history.save_immutable(ROOT/AUDIT, history.canonical(audit))
        update.write_json_atomic(path, result, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    print(json.dumps(audit, ensure_ascii=False))


if __name__ == '__main__':
    main()
