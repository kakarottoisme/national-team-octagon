"""Archive the current ETF minutes after close. Importing does not fetch or write."""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from backend_common import ETF_UNIVERSE, estimated_large_minutes, iso_market_date, parse_minutes, large_minute_summary
from backend_io import write_json_atomic

ROOT = Path(__file__).resolve().parent
E = list(ETF_UNIVERSE)


def g(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8", "ignore"))


def build_archive(fetch=None):
    """Return (date, summary, minutes) without touching the filesystem."""
    fetch = fetch or g
    from etf_groups import collect, VERSION
    minutes, members = collect(fetch)
    summary = large_minute_summary(minutes)
    date = next(iter(minutes.values()))['date']
    iso_date = iso_market_date(date)
    summary['总成交额']=round(sum(r['amt'] for r in minutes.values()),4)
    summary['各组成交额']={name:minutes[code]['amt'] for name,code in E}
    kline = fetch("https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param=sh000001,day,,,40,qfq")["data"]["sh000001"]
    kline = kline.get("day") or kline.get("qfqday")
    indices = [i for i, row in enumerate(kline) if row[0] == iso_date]
    if indices:
        i = indices[0]
        close, previous = float(kline[i][2]), float(kline[i-1][2])
        summary["上证收盘"] = close
        summary["上证涨跌幅"] = round((close / previous - 1) * 100, 2)
    return iso_date, summary, {"date": iso_date, "etfs": minutes, "members": members, "group_version": VERSION}


def add_index_minutes(minutes, directory, fetch=None):
    """One shared merge path for the CLI and scheduled archive entry.

    Closed same-day cached data is preferred; no optional fetch is necessary if
    all seven native minute series were already saved by the live workflow.
    """
    import datetime as dt
    from backfill_index_minutes import canonical_date, is_complete, merge_indices
    from index_quotes import INDEX_UNIVERSE, fetch_index_minutes
    date = canonical_date(minutes['date'])
    directory = Path(directory)
    result = minutes
    for cached in (directory/'minutes'/f'{date}.json', directory/'live.json'):
        try:
            candidate = json.loads(cached.read_text(encoding='utf-8'))
            if canonical_date(candidate.get('date', '')) != date:
                continue
            if cached.name == 'live.json':
                stamp = dt.datetime.fromisoformat(candidate['updated'])
                if stamp.date().isoformat() != date or stamp.time() < dt.time(15):
                    continue
            for code, row in (candidate.get('index_minutes') or {}).items():
                native = dict(row)
                native.setdefault('interval_minutes', 1)
                native.setdefault('source', 'tencent_minutes')
                native.setdefault('source_url', 'https://web.ifzq.gtimg.cn/appstock/app/minute/query?code='+code)
                native.setdefault('price_type', 'minute_quote')
                native.setdefault('interpolated', False)
                result = merge_indices(result, {code:native})
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            continue
    complete = lambda: all(code in result.get('index_minutes', {}) and
                           result['index_minutes'][code].get('interval_minutes', 1) == 1 and
                           is_complete(result['index_minutes'][code], 1)
                           for _, code in INDEX_UNIVERSE)
    if not complete():
        for code, row in fetch_index_minutes(date.replace('-', ''), fetch=fetch).items():
            try:
                native = dict(row)
                native.update(interval_minutes=1, source='tencent_minutes',
                              source_url='https://web.ifzq.gtimg.cn/appstock/app/minute/query?code='+code,
                              price_type='minute_quote', interpolated=False)
                result = merge_indices(result, {code:native})
            except (ValueError, TypeError, KeyError, OverflowError):
                continue
    return result


def validate_complete(summary, minutes, date):
    """Business completeness, not file existence or a successful process exit."""
    import math
    from backfill_index_minutes import canonical_date, is_complete
    from index_quotes import INDEX_UNIVERSE
    if canonical_date(minutes.get('date', '')) != date:
        raise ValueError('八宫格存档日期不匹配')
    required = [f'{m//60:02d}{m%60:02d}' for start,end in ((570,690),(780,900))
                for m in range(start,end+1)]
    if set(minutes.get('etfs', {})) != {code for _,code in E}:
        raise ValueError('七ETF存档不完整')
    calculated = {}
    if date>='2026-12-02' and minutes.get('group_version')!='etf-groups-v1':
        raise ValueError('ETF分组版本未更新，不能将旧单标的归档冒充合计')
    for name, code in E:
        row = minutes['etfs'][code]
        if (not set(required).issubset(row.get('t', [])) or
                row['t'] != sorted(set(row['t'])) or
                not len(row['t']) == len(row.get('p', [])) == len(row.get('a', []))):
            raise ValueError(code+' 交易分钟不完整或不对齐')
        if 'date' in row and canonical_date(row['date']) != date:
            raise ValueError(code+' 分时日期不匹配')
        for value in [row.get('pre'), *row['p']]:
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(code+' 价格/前日基准无效')
        for value in row['a']:
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value < 0:
                raise ValueError(code+' 分钟成交额无效')
        calculated[name] = estimated_large_minutes(row['a'])
    calculated = large_minute_summary(minutes['etfs'])
    if any(summary.get(key) != value for key,value in calculated.items()):
        raise ValueError('ETF分钟重算摘要不一致')
    if (not isinstance(summary.get('上证收盘'),(int,float)) or summary['上证收盘'] <= 0 or
            not math.isfinite(summary['上证收盘']) or
            not isinstance(summary.get('上证涨跌幅'),(int,float)) or not math.isfinite(summary['上证涨跌幅'])):
        raise ValueError('上证同日收盘或涨跌幅无效')
    for _,code in INDEX_UNIVERSE:
        row = minutes.get('index_minutes', {}).get(code, {})
        if (row.get('interval_minutes',1) != 1 or row.get('interpolated',False) or
                not row or canonical_date(row.get('date','')) != date or not is_complete(row,1)):
            raise ValueError(code+' 同日完整1分钟指数存档缺失')
    return True


def observation_values(packet):
    """Compare measurements, not fetch URLs, collection notes or publication times."""
    fields=('date','t','p','a','pre','amt','net_buy','ob','os','px','interval_minutes','members','member_amt')
    return {'group_version':packet.get('group_version'),
            'etfs':{c:{k:r.get(k) for k in fields} for c,r in packet.get('etfs',{}).items()},
            'members':{c:{k:r.get(k) for k in fields} for c,r in packet.get('members',{}).items()},
            'index_minutes':{c:{k:r.get(k) for k in ('date','t','p','pre','interval_minutes','interpolated')} for c,r in packet.get('index_minutes',{}).items()}}


def apply_complete(directory, date, summary, minutes, old_observed_at=None):
    """Validated same-day revision with immutable old pair, CAS and rollback on error."""
    import copy, datetime as dt, hashlib
    directory = Path(directory)
    hp, mp = directory/'history.json', directory/'minutes'/f'{date}.json'
    old_h = hp.read_bytes() if hp.exists() else b'{}'
    old_m = mp.read_bytes() if mp.exists() else None
    history = json.loads(old_h)
    validate_complete(summary, minutes, date)
    if (date in history) != (old_m is not None):
        raise ValueError('单边归档，停止覆盖')
    from archive_index import build as build_index
    index_path = directory/'archive-index.json'
    old_index = index_path.read_bytes() if index_path.exists() else None
    index = build_index(directory, {date:(summary,minutes)})
    revision = None
    if old_m is not None:
        previous = json.loads(old_m)
        validate_complete(history[date], previous, date)
        if history[date] == summary and observation_values(previous) == observation_values(minutes):
            return []
        old_stamp = previous.get('archive_observed_at') or previous.get('archive_provenance',{}).get('snapshot_updated') or old_observed_at
        new_stamp = minutes.get('archive_observed_at') or minutes.get('archive_provenance',{}).get('snapshot_updated')
        def stamp(value):
            t=dt.datetime.fromisoformat(value)
            if t.date().isoformat()!=date or t.time()<dt.time(15):raise ValueError('归档快照时间无效')
            return t.replace(tzinfo=None)
        if not old_stamp or not new_stamp:raise ValueError('缺少旧/新快照时间证据，停止自动覆盖')
        if stamp(new_stamp) <= stamp(old_stamp):return []
        digest=hashlib.sha256(old_m+json.dumps(history[date],sort_keys=True).encode()).hexdigest()
        revision=directory/'archive_revisions'/date/(digest+'.json')
        backup={'date':date,'summary':copy.deepcopy(history[date]),'minutes':previous,'minutes_sha256':hashlib.sha256(old_m).hexdigest()}
        if revision.exists() and json.loads(revision.read_text()) != backup:raise ValueError('旧版存档冲突')
    if (hp.read_bytes()!=old_h or (mp.read_bytes() if mp.exists() else None)!=old_m or
            (index_path.read_bytes() if index_path.exists() else None)!=old_index):
        raise ValueError('归档并发变化，停止覆盖')
    history[date]=summary
    if revision is not None and not revision.exists():write_json_atomic(revision,backup,ensure_ascii=False,indent=1)
    try:
        write_json_atomic(mp,minutes,separators=(',',':'))
        write_json_atomic(hp,dict(sorted(history.items())),ensure_ascii=False,indent=1)
        write_json_atomic(index_path,index,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    except Exception:
        from backend_io import write_text_atomic
        if old_m is not None:write_text_atomic(mp,old_m.decode())
        elif mp.exists():mp.unlink()
        write_text_atomic(hp,old_h.decode())
        if old_index is not None:write_text_atomic(index_path,old_index.decode())
        elif index_path.exists():index_path.unlink()
        raise
    paths=['data/history.json',f'data/minutes/{date}.json','data/archive-index.json']
    if revision is not None:paths.append('data/'+str(revision.relative_to(directory)))
    return paths


def main(data_dir=None, fetch=None, include_indices=True):
    date, summary, minutes = build_archive(fetch=fetch)
    directory = Path(data_dir) if data_dir is not None else ROOT / "data"
    if include_indices:
        import datetime as dt
        minutes = add_index_minutes(minutes, directory, fetch=fetch)
        minutes['archive_observed_at'] = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat()
        from restore_archive_snapshot import prior_archive_time
        apply_complete(directory,date,summary,minutes,prior_archive_time(directory.parent,date))
        print(date, summary)
        return 0
    history_path = directory / "history.json"
    history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else {}
    history[date] = summary
    write_json_atomic(history_path, dict(sorted(history.items())), ensure_ascii=False, indent=1)
    # Keep the historical archive's ASCII JSON encoding and compact separators.
    write_json_atomic(directory / "minutes" / f"{date}.json", minutes, separators=(",", ":"))
    print(date, summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
