#!/usr/bin/env python3
"""Rebase the 2026-12-09..2026-12-24 forward segment and today's preview onto the N6 rule.

The backtest proxy already runs on the new rule through 2026-12-08. The twelve sessions after
it were published under the old rule; this script replays them from the 12-08 ledger with the
production close writer (official CSVs, same fees, D2 from 12-09), rewrites the forward rows,
rebuilds the 12-24 close book and regenerates the 12-25 preview from the saved 14:43 quotes.
Published timestamps are unchanged: no trade is replayed, nothing is re-sent.
"""
import argparse, copy, datetime as dt, json, math, shutil

import ic_mo_engine as engine
import ic_mo_forward_watch as watch
import ic_mo_history as store
import ic_mo_iv as iv
import ic_mo_rolln6_history as hist
import ic_mo_simulation as sim
import ic_mo_update as update
from ic_mo_fees import FEE_POLICY

ROOT = hist.ROOT
ARCHIVE = ROOT / 'data/ic_mo_archive/before-rolln6-forward-rebase.json'
SESSIONS = ['2026-12-09', '2026-12-10', '2026-12-11', '2026-12-14', '2026-12-15', '2026-12-16',
            '2026-12-17', '2026-12-18', '2026-12-21', '2026-12-22', '2026-12-23', '2026-12-24']


def sessions(index500, index1000):
    rows, _ = hist.extend(hist.frozen(ROOT / hist.INPUT))
    if len(rows) != 1062:
        raise ValueError('unexpected proxy length before the forward tail')
    prior = rows[-1]
    for date in SESSIONS:
        if date not in index500 or date not in index1000:
            raise ValueError('index close missing ' + date)
        window = [index500[d] for d in sorted(index500) if d <= date][-250:]
        if len(window) != 250:
            raise ValueError('short MA250 window ' + date)
        ymd = date.replace('-', '')
        url = update.CSV_URL.format(ym=ymd[:6], dd=ymd[6:], ymd=ymd)
        _, snap, meta = update.fetch_official_snapshot(url, date, index500[date], index1000[date],
                                                       math.fsum(window) / 250)
        snap['sources'] = [{'url': url, 'sha256': meta['sha256']}]
        for code, q in snap['options'].items():
            q['prior_volume'] = prior['options'].get(code, {}).get('volume', 0)
        snap['mo_iv_gate_enabled'] = True
        rows.append(snap)
        prior = snap
    return rows


def live_row(old, state, snap, rec, at):
    nominal = sum(snap['futures'][k]['close'] * n * 200 for k, n in state['futures'].items())
    value = sum((snap['options'][k]['close'] if snap['options'][k]['close'] and snap['options'][k]['volume']
                 else snap['options'][k]['settle']) * n * 100 for k, n in state['options'].items())
    delta = sum(abs(snap['options'][k]['delta']) * snap['index1000'] * n * 100 for k, n in state['options'].items())
    row = copy.deepcopy(old)
    row.update(equity=state['equity'], cash=state['cash'], futures=copy.deepcopy(state['futures']),
               options=copy.deepcopy(state['options']), batches=copy.deepcopy(state['batches']),
               margin=sum(n * snap['futures'][k]['settle'] * 200 * .15 for k, n in state['futures'].items()),
               option_value=value, coverage=delta / nominal if nominal else None,
               protection_gap=max(0, nominal * engine.CFG['put_cover'] - delta),
               atm_iv=copy.deepcopy(snap['atm_iv']), a=rec['a'], b=state['b'], c=rec['c'], d=rec['d'],
               trades=copy.deepcopy(rec['trades']), rule_version=iv.CURRENT_RULE_VERSION, recomputed_at=at)
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    path = ROOT / 'data/ic_mo_strategy.json'
    raw = path.read_bytes()
    packet = json.loads(raw)
    if packet.get('rolln6_rebase') or packet['simulation'].get('reviewed_date') != '2026-12-24':
        raise ValueError('packet already rebased or not at the 12-24 close')
    index500 = update.index_series(update.fetch(update.legacy.INDEX_URL))
    index1000 = update.index_series(update.fetch(update.INDEX1000))
    snaps = sessions(index500, index1000)
    head = snaps[:1062]
    state, rows, _ = hist.replay(head)
    if abs(state['equity'] - packet['history_refresh']['metrics']['terminal_equity']) > 0.01:
        raise ValueError('backtest proxy no longer reproduces the published terminal')
    if state['date'] != '2026-12-08':
        raise ValueError('unexpected history terminal date')
    work = copy.deepcopy(packet)
    work['simulation'].update(state=copy.deepcopy(state), events=[], reviewed_date='2026-12-08',
                              pending=None, before_day=None, preview_saved=None, snapshot=copy.deepcopy(head[-1]),
                              asof=head[-1]['asof'], holdings=update.holdings(state, head[-1]))
    work['latest'] = '2026-12-08'
    at = dt.datetime.now(update.TZ).isoformat(timespec='seconds')
    old_rows = {r['date']: r for r in packet['history_live']}
    pubs = {h['snapshot_meta']['date']: h['published_at'] for h in packet.get('signal_history', []) if h.get('phase') == 'close'}
    live = []
    for snap in snaps[1062:]:
        if not sim.book_close(work, snap, update.holdings, pubs.get(snap['date']) or snap['asof']):
            raise ValueError('close rebase refused ' + snap['date'])
        rec = work['close']
        work['latest'] = snap['date']
        live.append(live_row(old_rows[snap['date']], work['simulation']['state'], snap, rec, at))
    today = packet['preview']['snapshot']
    if today['date'] != '2026-12-25':
        raise ValueError('saved preview is not today')
    work['preview'] = None
    if not sim.save_preview(work, today, update.holdings, packet['preview']['published_at']):
        raise ValueError('preview rebase refused')
    old_watch = work.pop(watch.KEY, None)
    packet.pop(watch.KEY, None)
    out = copy.deepcopy(work)
    out['history_live'] = live
    out['rolln6_rebase'] = {'at': at, 'previous_packet_sha256': hist.sha(raw), 'rows': len(live),
                            'start': live[0]['date'], 'end': live[-1]['date'],
                            'rule_version': iv.CURRENT_RULE_VERSION,
                            'note': '12-09起前向记录按新规则重算；原发布时刻、参考时刻与成交日志结构保留，不重播成交、不重发通知'}
    out['generation'] = packet['generation'] + 1
    out['updated'] = at
    if not watch.initialize(out):
        raise ValueError('cannot seed the forward comparison on the rebased ledger')
    if old_watch:
        out[watch.KEY]['prior_observation'] = old_watch
    import ic_mo_coordinator as coordinator
    coordinator.validate_close_policy(out)
    if not coordinator.ready(out, 'close', '2026-12-24'):
        raise ValueError('rebased close book is not publishable')
    if not coordinator.ready(out, 'preview', '2026-12-25'):
        raise ValueError('rebased preview is not publishable')
    result = {'at': at, 'equity_1224': out['simulation']['state']['equity'],
              'ic_target': out['close']['ic_target'], 'mo_target': out['close']['mo_target'],
              'preview_ic': out['preview']['ic_target'], 'preview_mo': out['preview']['mo_target'],
              'rows': [(r['date'], round(r['equity'], 2)) for r in live],
              'previous': {'equity_1224': packet['simulation']['state']['equity'],
                           'ic_target': packet['close']['ic_target'], 'mo_target': packet['close']['mo_target']}}
    if args.apply:
        if ARCHIVE.exists():
            raise ValueError('rebase archive exists')
        store.save_immutable(ARCHIVE, raw)
        update.write_json_atomic(path, out, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
