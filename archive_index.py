"""Local, source-free index of verified ETF minute archives for the dashboard.

Store hashes, original summaries and a derived abnormal-turnover field.
The UI reads this index instead of downloading every archived minute file.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
from collections import deque
from backend_common import ETF_GROUPS
from etf_abnormal import VERSION as ABNORMAL_VERSION, LOOKBACK, minute_amounts, summarize
from backend_io import write_json_atomic

VERSION = 'archive-index-1'
FILENAME = 'archive-index.json'

def finite(value, positive=False):
    return type(value) in (int, float) and math.isfinite(value) and (value > 0 if positive else value >= 0)

def complete(packet, date):
    if packet.get('date', '').replace('-', '') != date.replace('-', '') or packet.get('group_version') != 'etf-groups-v1':
        return False
    if packet.get('session_contract') == 'ths-etf-minute-241-v1':
        from backfill_etf_minutes import valid_packet
        return valid_packet(packet, date)
    # The original Tencent 242-point / legacy 48-bar path remains strict.
    common = None
    for _, members in ETF_GROUPS:
        row = packet.get('etfs', {}).get(members[0], {})
        step = row.get('interval_minutes', 1)
        if step not in (1, 5):
            return False
        times = [f'{t//60:02d}{t%60:02d}' for a,b in ((570,690),(780,900)) for t in range(a+(5 if step==5 else 0),b+1,step)]
        if row.get('t') != times or (common is not None and common != times):
            return False
        if row.get('members') != list(members) or row.get('group_version') != 'etf-groups-v1' or not finite(row.get('pre'), True):
            return False
        if not all(isinstance(row.get(k), list) and len(row[k]) == len(times) for k in ('p','a')):
            return False
        if not all(finite(v, True) for v in row['p']) or not all(finite(v) for v in row['a']):
            return False
        common = times
    return True

def build(directory, replacements=None):
    directory = Path(directory)
    history = json.loads((directory/'history.json').read_bytes())
    replacements = replacements or {}
    history.update({date:summary for date,(summary,_) in replacements.items()})
    paths = {p.stem:p for p in (directory/'minutes').glob('*.json')}
    candidates = sorted(set(paths)|set(replacements))
    records = {}
    previous = deque(maxlen=LOOKBACK)
    for date in candidates:
        if date not in history or not finite(history[date].get('上证收盘'), True):
            continue
        if date in replacements:
            summary, packet = replacements[date]
            raw = json.dumps(packet, separators=(',',':')).encode()
        else:
            raw = paths[date].read_bytes()
            packet = json.loads(raw)
        if not complete(packet, date):
            continue
        current = minute_amounts(packet, date)
        records[date] = {'summary':history[date], 'minutes_sha256':hashlib.sha256(raw).hexdigest(),
                         'interval_minutes':next(iter(packet['etfs'].values())).get('interval_minutes',1),
                         'abnormal_turnover':summarize(current, previous)}
        previous.append(current)
    dates = sorted(records)
    return {'schema':VERSION, 'group_version':'etf-groups-v1', 'abnormal_version':ABNORMAL_VERSION, 'count':len(dates),
            'first':dates[0] if dates else None, 'last':dates[-1] if dates else None,
            'dates':dates, 'records':records}

def write(directory):
    directory = Path(directory)
    candidate = build(directory)
    path = directory/FILENAME
    if path.exists() and json.loads(path.read_bytes()) == candidate:
        return False
    write_json_atomic(path, candidate, ensure_ascii=False, separators=(',',':'), allow_nan=False)
    return True

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path(__file__).resolve().parent/'data')
    args = parser.parse_args()
    changed = write(args.data_dir)
    index = json.loads((args.data_dir/FILENAME).read_bytes())
    print(json.dumps({'changed':changed, 'count':index['count'], 'first':index['first'], 'last':index['last'],
                      'bytes':(args.data_dir/FILENAME).stat().st_size}))

if __name__ == '__main__':
    main()
