#!/usr/bin/env python3
"""Cloud coordinator: one existing Actions writer; local state and read-only checks."""
import argparse
import datetime as dt
import fcntl
import json
from pathlib import Path
import subprocess
import time
from backend_io import write_json_atomic
from market_calendar import TZ, is_trading_day
from ic_mo_update import CLOSE_SCHEDULE_START,PREVIEW_START,PREVIEW_REFERENCE_START,PREVIEW_END,close_target_day
from ic_mo_iv import STRATEGY_CODE, RULE_VERSION, D_PROTECTION_RULE_VERSION, record_version_matches
from ic_mo_engine import CFG
from futures_pages_sync import served

ROOT = Path(__file__).resolve().parent
REPO = 'kakarottoisme/national-team-octagon'
WORKFLOW = 'ic-mo-signal.yml'
ACTIVE = ('queued', 'in_progress', 'waiting', 'pending', 'requested')

def gh(*args):
    try:
        return subprocess.check_output(['gh', *args], stderr=subprocess.PIPE, timeout=45).decode()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise ValueError('GitHub请求未确认；停止，不重放写入') from None

def workflow_active(call=gh):
    endpoint = f'repos/{REPO}/actions/workflows/{WORKFLOW}/runs'
    metadata = json.loads(call('api', f'repos/{REPO}/actions/workflows/{WORKFLOW}'))
    if metadata.get('path') != '.github/workflows/'+WORKFLOW or metadata.get('state') != 'active':
        raise ValueError('既有组合工作流不可用；不启动其他入口')
    for status in ACTIVE:
        result = json.loads(call('api', endpoint, '--method', 'GET', '-f', 'per_page=1', '-f', 'status='+status))
        if result.get('total_count', 0):
            return True
    return False

def preview_timing_valid(snapshot, day):
    """Check the writer's collection clock, not the oldest quote's window.

    asof remains the real earliest accepted quote. Freshness is measured at
    collection completion, never at notification/Pages time. Missing evidence
    fails closed and must not cause another dispatch of an executed preview.
    """
    def stamp(value):
        try:
            value = dt.datetime.fromisoformat(value)
        except (TypeError, ValueError):
            raise ValueError('预判时间证据无效') from None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError('预判时间证据缺少时区')
        return value.astimezone(TZ)

    quote = stamp(snapshot.get('asof'))
    sources = snapshot.get('sources')
    if not isinstance(sources, list):
        raise ValueError('预判缺少采集完成时间证据')
    collected = [stamp(s['collected_at']) for s in sources
                 if isinstance(s, dict) and 'collected_at' in s]
    if not collected:
        raise ValueError('预判缺少采集完成时间证据')
    for end in collected:
        if end.date().isoformat() != day or not PREVIEW_START <= end.time() < PREVIEW_END:
            raise ValueError('预判采集完成时间超出有效窗口')
        if quote.date().isoformat() != day or not -10 <= (end-quote).total_seconds() <= 180:
            raise ValueError('预判报价在采集完成时过时或日期不一致')
    return True


def ready(packet, mode, day):
    if packet.get('schema') != 'ic-mo-model-1' or not packet.get('simulation'):
        raise ValueError('组合包结构无效')
    record = packet.get(mode)
    sim = packet['simulation']
    if not record or record.get('snapshot', {}).get('date') != day:
        return False
    if not record_version_matches(packet, record.get('rule_version'), day):
        return False
    snapshot = record['snapshot']
    asof = dt.datetime.fromisoformat(snapshot['asof'])
    if mode == 'preview' and (asof.tzinfo is None or asof.utcoffset() is None):
        raise ValueError('预判时间证据缺少时区')
    asof = asof.astimezone(TZ)
    if asof.date().isoformat() != day:
        raise ValueError('组合参考日期不一致')
    for key, maximum in [('a', 10), ('b', 2), ('d', 4), ('ic_lots', 10)]:
        value = record.get(key)
        if type(value) is not int or not 0 <= value <= maximum:
            raise ValueError('组合手数校验失败')
    if record.get('c') not in (-2, 0, 2):
        raise ValueError('C手数校验失败')
    for targets in (record.get('ic_target'), record.get('mo_target')):
        if not isinstance(targets, dict) or any(type(n) is not int or n < 0 for n in targets.values()):
            raise ValueError('组合目标校验失败')
    if sum(record['ic_target'].values()) != record['ic_lots']:
        raise ValueError('IC目标总数不一致')
    if mode == 'preview':
        if day not in (sim.get('preview_saved'), sim.get('preview_executed')) or not PREVIEW_REFERENCE_START <= asof.time() < PREVIEW_END:
            return False
        return preview_timing_valid(snapshot, day)
    if sim.get('reviewed_date') != day or packet.get('latest') != day:
        return False
    if sim.get('accounting') and day > sim['accounting_anchor']:
        state, post = sim['state'], record.get('post_close_holdings')
        if (record.get('review', {}).get('execution') != 'same_close_model' or not post
                or state.get('date') != day or post.get('state_date') != day
                or post.get('asof') != snapshot['asof'] or post != sim.get('holdings')
                or state['futures'] != record['ic_target'] or state['options'] != record['mo_target']
                or {p['code']:p['qty'] for p in post['ic']} != record['ic_target']
                or {p['code']:p['qty'] for p in post['mo']} != record['mo_target']
                or sim.get('pending') is not None):
            raise ValueError('收盘信号与同批模拟仓不一致')
    return True


def preview_writer_action(packet, started_day, now):
    """Gate all preview nodes through the same packet and collection window."""
    now = now.astimezone(TZ)
    if now.date() != started_day:
        raise ValueError('preview runner crossed trading date; no collection')
    day = started_day.isoformat()
    if ready(packet, 'preview', day):
        return 'verify_only'
    previous = packet.get('preview') or {}
    if day in (packet['simulation'].get('preview_saved'), packet['simulation'].get('preview_executed')) or previous.get('snapshot', {}).get('date') == day:
        raise ValueError('today preview already exists but is invalid; preserve it, do not replay')
    if not PREVIEW_START <= now.time() < PREVIEW_END:
        raise ValueError('preview window closed or not open; no qualifying packet, no collection')
    return 'collect'


CLOSE_FALLBACK_AT = dt.time(17, 20)


def close_writer_action(packet, day):
    """Classify an eligible business date; never overwrite a partial or newer close."""
    if ready(packet, 'close', day):
        return 'verify_only'
    sim = packet['simulation']
    record = packet.get('close') or {}
    markers = (packet.get('latest'), sim.get('reviewed_date'),
               packet.get('state', {}).get('date'), sim.get('state', {}).get('date'),
               record.get('snapshot', {}).get('date'))
    if any(d and d >= day for d in markers):
        if len(set(markers)) == 1 and markers[0] > day and ready(packet, 'close', markers[0]):
            return 'superseded'
        raise ValueError('close already exists but is invalid; preserve it, do not replay')
    if not markers[0] or len(set(markers)) != 1 or not ready(packet, 'close', markers[0]):
        raise ValueError('last close ledger not verified; do not advance')
    return 'collect'


def validate_close_policy(packet):
    expected = D_PROTECTION_RULE_VERSION if packet.get('d_protection_transition') else RULE_VERSION
    policy = packet.get('policy') or {}
    if (packet.get('strategy_code') != STRATEGY_CODE or packet.get('rule_version') != expected
            or policy.get('version') != expected or policy.get('strategy_code') != STRATEGY_CODE
            or policy.get('put_cover') != CFG['put_cover']
            or (packet.get('config') or {}).get('put_cover') != CFG['put_cover']):
        raise ValueError('close production policy inconsistent; no dispatch or collection')


def coordinate(root, mode, now, state, persist, active=workflow_active, call=gh,
               check=served, trading=is_trading_day):
    now = now.astimezone(TZ)
    start, end = (dt.time(14, 30), dt.time(15, 0)) if mode == 'preview' else (CLOSE_SCHEDULE_START, dt.time(23, 59, 59, 999999))
    if not start <= now.time() < end or not trading(now.date()):
        return {'state': 'skip_window', 'notify': False}
    day = now.date().isoformat()
    packet = json.loads((Path(root)/'data/ic_mo_strategy.json').read_bytes())
    if mode == 'close':
        validate_close_policy(packet)
        action = close_writer_action(packet, day)
        if action == 'superseded':
            return {'state': 'superseded', 'notify': False, 'date': day, 'mode': mode}
    # Any same-day executed preview is immutable, including a pre-adjustment early one.
    # Do not dispatch/re-execute it merely to make its timestamp meet the new window.
    already_executed=mode=='preview' and day in (packet['simulation'].get('preview_saved'),packet['simulation'].get('preview_executed')) and (packet.get('preview') or {}).get('snapshot',{}).get('date')==day
    if already_executed and not ready(packet,mode,day):
        return {'state':'existing_preview_outside_new_window','notify':False,'date':day,'mode':mode,'reference_time':packet['preview']['snapshot']['asof']}
    if ready(packet, mode, day):
        if check(['data/ic_mo_strategy.json'], root=root):
            return {'state': 'ready', 'notify': False, 'date': day, 'mode': mode,
                    'reference_time': packet[mode]['snapshot']['asof']}
        followup = now+dt.timedelta(minutes=1)
        result = {'state': 'publication_pending', 'notify': False, 'date': day}
        if followup.date() == now.date() and followup.time() < end:
            result['followup_at'] = followup.isoformat(timespec='seconds')
        return result
    if mode == 'close':
        key = day+'-close'
        if now.time() < CLOSE_FALLBACK_AT:
            status = 'awaiting_scheduled_close'
        elif state.get(key):
            status = 'dispatch_already_reserved'
        elif active():
            status = 'existing_writer'
        else:
            state[key] = 'reserved'
            persist(state)
            call('workflow', 'run', WORKFLOW, '--repo', REPO, '--ref', 'main',
                 '-f', 'mode=close', '-f', 'close_date='+day)
            state[key] = 'accepted'
            persist(state)
            status = 'writer_requested'
        result = {'state': status, 'notify': False, 'date': day, 'mode': mode}
        followup = min(now+dt.timedelta(minutes=10),dt.datetime.combine(now.date(),CLOSE_FALLBACK_AT,TZ)) if now.time()<CLOSE_FALLBACK_AT else now+dt.timedelta(minutes=10)
        if followup.date() == now.date() and followup.time() < end:
            result['followup_at'] = followup.isoformat(timespec='seconds')
        return result
    key = day+'-'+mode
    if active():
        status = 'existing_writer'
    elif state.get(key):
        # Accepted or unknown dispatch must never be blindly replayed.
        status = 'dispatch_already_reserved'
    else:
        state[key] = 'reserved'
        persist(state)
        call('workflow', 'run', WORKFLOW, '--repo', REPO, '--ref', 'main', '-f', 'mode='+mode)
        state[key] = 'accepted'
        persist(state)
        status = 'writer_requested'
    targets = [PREVIEW_START, dt.time(14, 45), dt.time(14, 46), dt.time(14, 50)]
    followup = next((dt.datetime.combine(now.date(), t, TZ) for t in targets if t > now.time()), None)
    result = {'state': status, 'notify': False, 'date': day, 'mode': mode}
    if followup and followup.time() < end:
        result['followup_at'] = followup.isoformat(timespec='seconds')
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('preview', 'close'), required=True)
    parser.add_argument('--state-dir', type=Path, required=True)
    args = parser.parse_args()
    args.state_dir.mkdir(parents=True, exist_ok=True)
    path = args.state_dir/'ic-mo-execution.json'
    with (args.state_dir/'ic-mo-execution.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(path.read_bytes()) if path.exists() else {}
        persist = lambda d: write_json_atomic(path, d, ensure_ascii=False, indent=2)
        started = dt.datetime.now(TZ)
        timer = time.monotonic()
        try:
            result = coordinate(ROOT, args.mode, started, state, persist)
        except Exception as exc:
            result = {'state': 'unresolved', 'notify': False, 'reason': str(exc)}
        log = {'stage': 'coordinator', 'mode': args.mode, 'at': started.isoformat(timespec='seconds'),
               'elapsed_seconds': round(time.monotonic()-timer, 3), 'result': result}
        with (args.state_dir/'ic-mo-timing.jsonl').open('a') as stream:
            stream.write(json.dumps(log, ensure_ascii=False)+'\n')
        print(json.dumps(result, ensure_ascii=False))

if __name__ == '__main__':
    main()
