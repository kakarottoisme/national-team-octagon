"""Keep one GitHub runner warm per market session; publish only changed live data.

The existing five-minute schedule remains a restart opportunity, not one queue per
successful refresh. This module never starts work on import and never changes
holdings, strategy, frontend, or archive data.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from backend_common import ETF_UNIVERSE
from backend_io import write_json_atomic
from market_calendar import TZ, in_live_session, is_trading_day

ROOT = Path(__file__).resolve().parent
INTERVAL = 300
CLOSE_INTERVAL = 120
MARKET_CLOSE_START = dt.time(15, 6)
MARKET_CLOSE_END = dt.time(17, 0)
MARKET_PATH = 'data/market_turnover.json'


class PublishError(RuntimeError):
    """Stop on ambiguous git outcomes rather than replacing shared work."""


class PublicationPending(PublishError):
    """Push is confirmed; retry only publication, never recollect or recommit."""
    def __init__(self, paths):
        self.paths = tuple(paths)
        super().__init__('data pushed but Pages unverified; no duplicate write')


def session_end(now):
    now = now.astimezone(TZ)
    if not is_trading_day(now.date()):
        return None
    minute = now.hour * 60 + now.minute
    if 533 <= minute <= 695:  # 08:53 warm-up; collect only from 09:15.
        return now.replace(hour=11, minute=35, second=59, microsecond=0)
    if 763 <= minute < 1020:  # 12:43 warm-up; ETF to 15:05, then close verification to 17:00.
        return now.replace(hour=17, minute=0, second=0, microsecond=0)
    return None


def validate_payload(payload, now):
    """Reject yesterday, mixed dates, empty series and invalid prices."""
    day = now.astimezone(TZ).strftime('%Y%m%d')
    if payload.get('date') != day:
        raise ValueError('ETF source has not published the current trading day')
    expected = {code for _, code in ETF_UNIVERSE}
    if set(payload.get('etfs', {})) != expected:
        raise ValueError('incomplete ETF universe')
    for code in expected:
        row = payload['etfs'][code]
        if row.get('date') != day:
            raise ValueError('mixed ETF trading dates')
        ticks, prices, amounts = row.get('t', []), row.get('p', []), row.get('a', [])
        if not ticks or not (len(ticks) == len(prices) == len(amounts)):
            raise ValueError('empty or misaligned ETF minutes')
        tick = str(ticks[-1])
        if len(tick) != 4 or not tick.isdigit() or int(tick[:2]) > 23 or int(tick[2:]) > 59:
            raise ValueError('invalid latest ETF minute')
        local = now.astimezone(TZ)
        last = local.replace(hour=int(tick[:2]), minute=int(tick[2:]), second=0, microsecond=0)
        age = (local - last).total_seconds()
        # Some Tencent points label the minute ahead. Never relabel stale same-day
        # quotes as fresh merely because the collector ran again.
        if not -120 <= age <= 600:
            raise ValueError('stale or future ETF minute; previous data kept')
        if any(not math.isfinite(float(p)) or float(p) <= 0 for p in prices):
            raise ValueError('invalid ETF price')
        if any(not math.isfinite(float(a)) for a in amounts):
            raise ValueError('invalid minute amount')
    return payload


def meaningful(payload):
    return {key: value for key, value in payload.items() if key != 'updated'}


def merge_live_indices(day, candidate, prior):
    """Keep intact native same-day index observations when optional refresh regresses."""
    from index_quotes import INDEX_UNIVERSE
    times = [f'{m//60:02d}{m%60:02d}' for start, end in ((570, 690), (780, 900))
             for m in range(start, end + 1)]

    def valid(row):
        if not isinstance(row, dict) or row.get('date') != day:
            return False
        ticks, prices = row.get('t'), row.get('p')
        return (isinstance(ticks, list) and isinstance(prices, list) and
                0 < len(ticks) == len(prices) and ticks == times[:len(ticks)] and
                all(type(x) in (int, float) and math.isfinite(x) and x > 0 for x in prices))

    merged = {}
    for _, code in INDEX_UNIVERSE:
        current = candidate.get(code) if isinstance(candidate, dict) else None
        previous = prior.get(code) if isinstance(prior, dict) else None
        current, previous = (row if valid(row) else None for row in (current, previous))
        if current and (not previous or len(current['t']) >= len(previous['t'])):
            merged[code] = current
        elif previous:
            merged[code] = previous
    return merged


def git(*args, capture=False):
    result = subprocess.run(['git', *args], cwd=ROOT, timeout=60,
                            capture_output=True, text=True)
    if result.returncode:
        # Do not print HTTP credentials or raw git exception strings.
        raise PublishError('git operation failed: ' + args[0])
    return result.stdout.strip() if capture else None


def sync_main():
    if git('status', '--porcelain', capture=True):
        raise PublishError('checkout contains unpublished changes; stop without overwrite')
    git('fetch', '--depth=50', 'origin', 'main')
    if git('rev-list', 'origin/main..HEAD', capture=True):
        raise PublishError('unconfirmed local commit; stop without replay')
    git('merge', '--ff-only', 'origin/main')


def collect_candidate():
    # fetch_live.main keeps the original data formula, precision and optional
    # index-minute enrichment. Its output goes to a temporary file, not live.json.
    with tempfile.TemporaryDirectory(prefix='octagon-live-') as directory:
        target = Path(directory) / 'candidate.json'
        result = subprocess.run(
            [sys.executable, '-B', '-c',
             'import sys,fetch_live; fetch_live.main(output=sys.argv[1])', str(target)],
            cwd=ROOT, timeout=240, capture_output=True, text=True,
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        if result.returncode:
            raise ValueError('live collector failed; previous data kept')
        return json.loads(target.read_text(encoding='utf-8'))


def publish_once(clock=None, collect=None, market_collect=None, direction_collect=None):
    clock = clock or (lambda: dt.datetime.now(TZ))
    injected = collect is not None
    collect = collect or collect_candidate
    if not in_live_session(clock()):
        return 'outside session'
    sync_main()
    market_path = ROOT / 'data' / 'market_turnover.json'
    # Existing tests/injected ETF callers remain source-free unless explicitly enabled.
    if market_collect is None and not injected and market_path.exists():
        from market_turnover import candidate
        market_collect = lambda: candidate(ROOT, now=clock())
    market_before = market_path.read_bytes() if market_collect and market_path.exists() else None
    direction_path = ROOT / 'data' / 'market_direction.json'
    if direction_collect is None and not injected and direction_path.exists():
        from market_direction import candidate as direction_candidate
        direction_collect = lambda: direction_candidate(ROOT, now=clock())
    direction_before = direction_path.read_bytes() if direction_collect and direction_path.exists() else None
    with ThreadPoolExecutor(max_workers=3) as pool:
        etf_job = pool.submit(collect)
        direction_job = pool.submit(direction_collect) if direction_collect else None
        market_job = pool.submit(market_collect) if market_collect else None
        etf_error = None
        try: payload = validate_payload(etf_job.result(), clock())
        except Exception as exc: payload = None; etf_error = exc
        market = None
        if market_job:
            try:
                from market_turnover import validate
                market = validate(market_job.result())
            except Exception as exc:
                print(json.dumps({'event':'market_module_failed','attempt_at':clock().isoformat(),
                      'error_type':type(exc).__name__,'reason':str(exc),
                      'action':'keep_previous_market_snapshot'}),flush=True)
        direction = None
        if direction_job:
            try:
                from market_direction import validate as validate_direction
                direction = validate_direction(direction_job.result())
            except Exception as exc:
                print(json.dumps({'event':'direction_module_failed','attempt_at':clock().isoformat(),
                      'error_type':type(exc).__name__,'reason':str(exc),
                      'action':'keep_previous_direction_snapshot'}),flush=True)
    if not in_live_session(clock()):
        return 'collection completed outside session; candidate discarded'
    # Re-read main after collection: other tasks may have committed while HTTP ran.
    sync_main()
    if market_before is not None and market_path.read_bytes() != market_before:
        raise PublishError('concurrent market snapshot changed; discard candidate without overwrite')
    if direction_before is not None and direction_path.read_bytes() != direction_before:
        raise PublishError('concurrent direction estimate changed; candidate discarded')
    target = ROOT / 'data' / 'live.json'
    old = json.loads(target.read_text(encoding='utf-8'))
    if payload is not None and ('index_minutes' in payload or 'index_minutes' in old):
        payload_indices = payload.get('index_minutes')
        indices = merge_live_indices(payload['date'], payload_indices, old.get('index_minutes'))
        raw_indices = payload_indices if isinstance(payload_indices, dict) else {}
        payload['index_minutes'] = indices
        if len(indices) != 7 or any(indices[c] is not raw_indices.get(c) for c in indices):
            print(f'optional index refresh incomplete; kept {len(indices)}/7 same-day native series', flush=True)
    paths = []
    if payload is not None and meaningful(payload) != meaningful(old):
        write_json_atomic(target, payload, ensure_ascii=False, separators=(',', ':'))
        paths.append('data/live.json')
    if market is not None and (market_before is None or market != json.loads(market_before)):
        write_json_atomic(market_path, market, ensure_ascii=False, separators=(',', ':'))
        paths.append('data/market_turnover.json')
    if direction is not None and (direction_before is None or direction != json.loads(direction_before)):
        write_json_atomic(direction_path, direction, ensure_ascii=False, separators=(',', ':'))
        paths.append('data/market_direction.json')
    if direction is not None:
        from market_direction import SUMMARY_PATH, display_summary
        summary_path = ROOT / SUMMARY_PATH
        summary = display_summary(direction)
        try: previous_summary = json.loads(summary_path.read_bytes())
        except (FileNotFoundError, ValueError): previous_summary = None
        if previous_summary != summary:
            write_json_atomic(summary_path, summary, ensure_ascii=False, separators=(',', ':'))
            paths.append(SUMMARY_PATH)
    if not paths:
        if etf_error: raise etf_error
        return 'no meaningful change'
    git('add', '--', *paths)
    published_time = payload['updated'] if payload is not None else clock().strftime('%Y-%m-%d %H:%M:%S')
    git('commit', '-m', 'live ' + published_time[11:16])
    for attempt in range(3):
        try:
            git('push', 'origin', 'HEAD:main')
            if market_job is not None or direction_job is not None:
                try:
                    from futures_pages_sync import main as verify_pages
                    verify_pages(paths + ['--timeout','120'])
                except Exception as exc:
                    raise PublicationPending(paths) from exc
            return 'published ' + published_time
        except PublishError as exc:
            if str(exc).startswith('data pushed but Pages'):raise
            if attempt == 2:
                raise
            git('fetch', '--depth=50', 'origin', 'main')
            try:
                git('rebase', 'origin/main')
            except PublishError:
                git('rebase', '--abort')
                raise PublishError('concurrent live conflict; local commit kept, no overwrite')
    raise PublishError('push not confirmed')


def market_close_window(now):
    now=now.astimezone(TZ)
    return MARKET_CLOSE_START<=now.time()<MARKET_CLOSE_END and is_trading_day(now.date())


def publish_market_close(clock=None, collect=None):
    from market_turnover import collect as read_close, integrity_state, validate
    from futures_pages_sync import main as verify_pages
    clock=clock or (lambda:dt.datetime.now(TZ));now=clock().astimezone(TZ)
    if not market_close_window(now):return 'outside market close recovery window'
    day=now.date().isoformat();sync_main()
    path=ROOT/MARKET_PATH;before=path.read_bytes();old=validate(json.loads(before))
    if integrity_state(old,day)=='verified':
        verify_pages([MARKET_PATH,'--timeout','120']);return 'market close already verified'
    collect=collect or (lambda old,now:read_close(old,now,close_only=True)[0])
    candidate=validate(collect(old,now))
    if candidate==old:return 'market close not ready; previous data kept'
    for field in ('daily','minutes'):
        if {d:r for d,r in candidate[field].items() if d!=day}!={d:r for d,r in old[field].items() if d!=day}:
            raise ValueError('close recovery cannot revise another date')
    if candidate.get('latest')!=day or integrity_state(candidate,day) not in ('verified','pending_daily'):
        return 'market close not ready; previous data kept'
    current=clock().astimezone(TZ)
    if current.date()!=now.date() or not market_close_window(current):return 'market close collection window ended'
    sync_main()
    if path.read_bytes()!=before:raise PublishError('concurrent market snapshot changed; no overwrite')
    write_json_atomic(path,candidate,ensure_ascii=False,separators=(',',':'))
    git('add','--',MARKET_PATH);git('commit','-m','market turnover close '+day)
    # Keep the same workflow concurrency group; retry only a confirmed unrelated branch advance.
    for attempt in range(2):
        try:
            git('push','origin','HEAD:main');break
        except PublishError:
            git('fetch','--depth=50','origin','main')
            head=git('rev-parse','HEAD',capture=True)
            if head==git('rev-parse','origin/main',capture=True):break
            if (attempt or not git('diff','--name-only','HEAD^','origin/main',capture=True)
                    or git('diff','--name-only','HEAD^','origin/main','--',MARKET_PATH,capture=True)):
                raise
            git('rebase','origin/main')
    verify_pages([MARKET_PATH,'--timeout','120'])
    return 'market close '+integrity_state(candidate,day)


def close_verified(result):
    return result in ('market close already verified', 'market close verified')


def run_market_close(now, once=False):
    end = now.replace(hour=MARKET_CLOSE_END.hour, minute=MARKET_CLOSE_END.minute, second=0, microsecond=0)
    while True:
        result = publish_market_close()
        print(result, flush=True)
        if close_verified(result) or once:
            return 0
        current = dt.datetime.now(TZ)
        remaining = (end - current).total_seconds()
        if remaining <= 0 or not market_close_window(current):
            print('market close recovery window ended', flush=True)
            return 0
        time.sleep(min(CLOSE_INTERVAL, remaining))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--turnover-close-only', action='store_true')
    args = parser.parse_args()
    now = dt.datetime.now(TZ)
    if args.turnover_close_only or market_close_window(now):
        return run_market_close(now, once=args.once)
    end = session_end(now)
    if end is None:
        print('not a verified trading-session window; no collection')
        return 0
    failures = 0
    pending_paths = None
    while dt.datetime.now(TZ) <= end:
        started = time.monotonic()
        result = None
        try:
            if pending_paths is not None:
                # Remote push already succeeded. Refresh before checking publication
                # so an older local version cannot wait forever after a later commit.
                sync_main()
                from futures_pages_sync import main as verify_pages
                verify_pages(list(pending_paths) + ['--timeout','120'])
                pending_paths = None
                result = 'publication recovered; no collection replay'
            elif market_close_window(dt.datetime.now(TZ)):
                result = publish_market_close()
            else:
                result = publish_once()
            failures = 0
            print(result, flush=True)
            if close_verified(result):
                return 0
        except PublicationPending as exc:
            pending_paths = exc.paths
            failures += 1
            print(json.dumps({'event':'publication_pending','paths':pending_paths,
                              'action':'retry publication only on next cycle'}),flush=True)
        except PublishError as exc:
            print(str(exc), flush=True)
            return 1  # Do not replay unknown write outcomes.
        except Exception as exc:
            failures += 1
            print(f'collection/publication failure {failures}: {type(exc).__name__}; previous data kept', flush=True)
        if args.once:
            return int(failures > 0)
        remaining = (end - dt.datetime.now(TZ)).total_seconds()
        if remaining <= 0:
            break
        # Fixed start-to-start cadence; retry close verification faster until final data lands.
        interval = CLOSE_INTERVAL if market_close_window(dt.datetime.now(TZ)) else INTERVAL
        time.sleep(min(max(1, interval - (time.monotonic() - started)), remaining))
    print('session ended; no collection during lunch or after close', flush=True)
    if pending_paths is not None:
        print(json.dumps({'event':'publication_unresolved_at_session_end','paths':pending_paths}),flush=True)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
