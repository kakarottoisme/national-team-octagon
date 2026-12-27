"""Index of IC+MO strategy archive ledgers under ``data/ic_mo_archive``.

Why this exists
---------------
The archive directory accumulates one close-history ledger per strategy
iteration (retired chain, fixed-Delta alternative, experimental variants).
The dashboard loads only the ledger named by
``data/ic_mo_strategy.json -> history_refresh.path`` and validates its
``rule_version`` against the packet. Research that picks a ledger by filename
or by the first frozen snapshot in a research folder reads a stale baseline.

This manifest:

* resolves the single authoritative current ledger through the packet pointer;
* lists every retired / alternative / experimental ledger with its
  ``rule_version``, period and headline metrics;
* classifies snapshots, verification files, version databases and inputs;
* exposes a ``--check`` mode that fails when the pointer, the current ledger or
  its metrics drift apart.

Reading entry for research / scripts::

    from ic_mo_archive_manifest import resolve_current
    current = resolve_current(ROOT)
    # current['path'], current['rule_version'], current['metrics']

CLI::

    python3 ic_mo_archive_manifest.py            # rewrite MANIFEST.json
    python3 ic_mo_archive_manifest.py --check    # validate only, exit 1 on drift
    python3 ic_mo_archive_manifest.py --current   # print current ledger JSON
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

from backend_io import write_json_atomic

SCHEMA = 'icmo-archive-manifest-1'
FILENAME = 'MANIFEST.json'
ARCHIVE_DIR = 'data/ic_mo_archive'
PACKET_PATH = 'data/ic_mo_strategy.json'

_METRIC_KEYS = ('start', 'end', 'days', 'initial', 'terminal_equity',
                'cagr', 'mdd', 'sharpe', 'calmar', 'fees')
_METRIC_TOLERANCE = 1e-6

CST = timezone(timedelta(hours=8))


def _load_json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _metrics(doc: dict) -> dict:
    m = doc.get('metrics') or {}
    return {k: m.get(k) for k in _METRIC_KEYS if k in m}


def _label(rule_version: str, strategy_code: str | None) -> str:
    if strategy_code == 'C95' or 'delta95' in rule_version:
        return 'C95 固定 Delta95 对照'
    if 'B30S60' in rule_version:
        return 'B30/S60 仓位窗（实验候选）'
    if '-N6' in rule_version:
        return 'N6 近月择约（现行）'
    if 'ROLL20' in rule_version:
        return 'ROLL20 近月·GROSS4·ENTRY-CFFEX'
    if 'B10S20' in rule_version:
        return 'B10/S20 仓位窗（B01）'
    if 'IV30' in rule_version:
        return 'IV30 隐波门槛'
    return '无 IV 门槛基线'


def _role(rule_version: str, strategy_code: str | None) -> str:
    if strategy_code == 'C95' or 'delta95' in rule_version:
        return 'alternative'
    if 'B30S60' in rule_version:
        return 'experimental'
    return 'retired'


def _stem(filename: str) -> str:
    """Normalize a ledger filename to its shared artifact stem."""
    name = filename
    for suffix in ('-close-history-verified.json', '-close-history.json',
                   '-history-verification.json', '-verification.json',
                   '-versions.sqlite3', '-inputs.json.gz',
                   '-history-verified.json'):
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return name.rsplit('.', 1)[0]


def load_packet(root: Path) -> dict:
    return _load_json(root / PACKET_PATH)


def resolve_current(root: Path) -> dict:
    """Return the authoritative current ledger pointer; raise on mismatch.

    This is the only sanctioned entry for reading production baseline metrics.
    """
    packet = load_packet(root)
    refresh = packet.get('history_refresh') or {}
    path = refresh.get('path')
    if not path:
        raise ValueError('packet history_refresh.path missing')
    ledger_path = root / path
    if not ledger_path.exists():
        raise ValueError(f'current ledger missing: {path}')
    doc = _load_json(ledger_path)
    if doc.get('rule_version') != refresh.get('rule_version'):
        raise ValueError(
            f'rule_version drift: packet {refresh.get("rule_version")!r} '
            f'vs ledger {doc.get("rule_version")!r} ({path})')
    return {
        'path': path,
        'rule_version': doc.get('rule_version'),
        'metrics': _metrics(doc),
        'basis': doc.get('basis') or refresh.get('basis'),
        'fee_policy': doc.get('fee_policy') or refresh.get('fee_policy'),
        'generated_at': doc.get('generated_at') or refresh.get('generated_at'),
        'rows': len(doc.get('rows') or []),
    }


def _chain(packet: dict) -> list[dict]:
    chain: list[dict] = []
    capacity = packet.get('capacity_upgrade') or {}
    if capacity.get('old_rule_version') and capacity.get('rule_version'):
        chain.append({
            'from_rule': capacity['old_rule_version'],
            'to_rule': capacity['rule_version'],
            'at': capacity.get('at'),
            'transition': 'capacity_upgrade',
        })
    for key in ('gross4_transition', 'roll20_transition'):
        t = packet.get(key) or {}
        if t.get('previous_rule'):
            chain.append({
                'from_rule': t['previous_rule'],
                'to_rule': None,
                'at': t.get('at') or t.get('registered_at'),
                'effective_date': t.get('execution_effective_date') or t.get('effective_date'),
                'transition': key,
            })
    d_prot = packet.get('d_protection_transition') or {}
    if d_prot.get('previous_rule'):
        chain.append({
            'from_rule': d_prot['previous_rule'],
            'to_rule': None,
            'effective_date': d_prot.get('effective_date'),
            'transition': 'd_protection_transition',
        })
    rolln6 = packet.get('rolln6_transition') or {}
    if rolln6.get('previous_rule'):
        chain.append({
            'from_rule': rolln6['previous_rule'],
            'to_rule': packet.get('rule_version'),
            'at': rolln6.get('at') or rolln6.get('registered_at'),
            'effective_date': rolln6.get('effective_date'),
            'transition': 'rolln6_transition',
        })
    return chain


def build(root: Path) -> dict:
    packet = load_packet(root)
    refresh = packet.get('history_refresh') or {}
    current_path = refresh.get('path')
    archive = root / ARCHIVE_DIR

    ledgers: list[dict] = []
    snapshots: list[dict] = []
    verifications: list[dict] = []
    databases: list[dict] = []
    inputs: list[dict] = []
    replay: list[dict] = []

    files = sorted(p.name for p in archive.iterdir() if p.is_file())
    by_stem: dict[str, list[str]] = {}
    for name in files:
        by_stem.setdefault(_stem(name), []).append(name)

    # Legacy map-style verification file keyed by rule_version (IV30 / ungated).
    legacy_ver: dict[str, dict] = {}
    legacy_ver_path = archive / 'verification.json'
    if legacy_ver_path.exists():
        legacy_ver = _load_json(legacy_ver_path)
    legacy_db = _relative(root, archive / 'history-versions.sqlite3') if (
        archive / 'history-versions.sqlite3').exists() else None

    for name in files:
        path = archive / name
        if name == FILENAME:
            continue
        if name.endswith('.sqlite3'):
            databases.append({'file': _relative(root, path), 'stem': _stem(name)})
            continue
        if name.endswith('.gz'):
            inputs.append({'file': _relative(root, path), 'stem': _stem(name)})
            continue
        if not name.endswith('.json'):
            continue
        try:
            doc = _load_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(doc, dict):
            continue

        if 'close-history' in name:
            rule = doc.get('rule_version') or ''
            code = doc.get('strategy_code')
            role = 'current' if _relative(root, path) == current_path else _role(rule, code)
            stem = _stem(name)
            def _paired(suffix: str) -> str | None:
                hit = next((x for x in by_stem.get(stem, []) if x.endswith(suffix)), None)
                return _relative(root, archive / hit) if hit else None
            verification = _paired('-verification.json') or _paired('-history-verification.json')
            database = _paired('-versions.sqlite3')
            if rule in legacy_ver:
                verification = verification or _relative(root, legacy_ver_path)
                database = database or legacy_db
            ledgers.append({
                'file': _relative(root, path),
                'role': role,
                'label': _label(rule, code),
                'rule_version': rule,
                'strategy_code': code,
                'period': {k: (_metrics(doc).get(k)) for k in ('start', 'end', 'days')},
                'metrics': _metrics(doc),
                'basis': doc.get('basis'),
                'fee_policy': doc.get('fee_policy'),
                'generated_at': doc.get('generated_at'),
                'rows': len(doc.get('rows') or []),
                'verification': verification,
                'database': database,
                'inputs': _paired('-inputs.json.gz'),
            })
        elif name.startswith('before-'):
            snapshots.append({
                'file': _relative(root, path),
                'rule_version': doc.get('rule_version'),
                'strategy_code': doc.get('strategy_code'),
                'predates': name[len('before-'):-len('.json')],
            })
        elif 'verification' in name:
            verifications.append({
                'file': _relative(root, path),
                'rule_version': doc.get('rule_version'),
                'strategy_code': doc.get('strategy_code'),
                'state': doc.get('state'),
            })
        elif name == 'same-close-forward-replay.json':
            replay.append({'file': _relative(root, path),
                           'note': '旧前向账本收盘重算验收档'})

    current = next((l for l in ledgers if l['role'] == 'current'), None)
    manifest = {
        'schema': SCHEMA,
        'generated_at': datetime.now(CST).isoformat(timespec='seconds'),
        'note': '现行账本以发布包 history_refresh 指针为准；其余账本仅作版本对照，不得写成当前生产成绩。',
        'current': {
            'rule_version': (current or {}).get('rule_version') or refresh.get('rule_version'),
            'path': current_path,
            'packet_rule_version': packet.get('rule_version'),
            'packet_rule_version_match': packet.get('rule_version') == refresh.get('rule_version'),
            'metrics': (current or {}).get('metrics') or refresh.get('metrics'),
        },
        'chain': _chain(packet),
        'conventions': [
            '现行账本唯一来源：data/ic_mo_strategy.json -> history_refresh.path；面板按 history_refresh.rule_version 校验账本。研究取数先读该指针，不按文件名或研究目录冻结快照挑账本。',
            '归档目录内其余 close-history 均为退役/对照/实验账本，只用于版本对照，不得写成当前生产成绩。',
            'before-*.json 是升级前发布包封存态，不是账本；*-versions.sqlite3 是版本库；*.gz 是重算输入；*-verification.json 是验收档。',
            '每次规则切换后：重算账本 -> 更新 history_refresh -> 重跑本脚本生成清单并通过 --check。',
            '指标口径：官方同日收盘代理；加法（固定仓位）与复利（净值连乘）分开列示，Calmar 必须同口径相除。',
        ],
        'ledgers': ledgers,
        'snapshots': sorted(snapshots, key=lambda x: x['file']),
        'verifications': sorted(verifications, key=lambda x: x['file']),
        'databases': sorted(databases, key=lambda x: x['file']),
        'inputs': sorted(inputs, key=lambda x: x['file']),
        'replay': replay,
    }
    return manifest


def check(root: Path) -> list[str]:
    problems: list[str] = []
    packet = load_packet(root)
    refresh = packet.get('history_refresh') or {}
    current_path = refresh.get('path')

    if packet.get('rule_version') != refresh.get('rule_version'):
        problems.append('packet rule_version 与 history_refresh.rule_version 不一致')
    if not current_path:
        problems.append('history_refresh.path 缺失')
        return problems

    ledger_path = root / current_path
    if not ledger_path.exists():
        problems.append(f'现行账本文件不存在: {current_path}')
        return problems

    doc = _load_json(ledger_path)
    if doc.get('rule_version') != refresh.get('rule_version'):
        problems.append(
            f'现行账本 rule_version 漂移: 指针 {refresh.get("rule_version")!r} / 账本 {doc.get("rule_version")!r}')

    ledger_metrics = _metrics(doc)
    refresh_metrics = refresh.get('metrics') or {}
    for key in ('terminal_equity', 'cagr', 'mdd', 'sharpe', 'calmar', 'days'):
        left, right = ledger_metrics.get(key), refresh_metrics.get(key)
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            if abs(left - right) > _METRIC_TOLERANCE:
                problems.append(f'现行账本 metrics.{key} 与指针摘要不一致: {left} vs {right}')
        elif left != right:
            problems.append(f'现行账本 metrics.{key} 与指针摘要不一致: {left!r} vs {right!r}')

    manifest = build(root)
    listed = {l['file'] for l in manifest['ledgers']}
    on_disk = {_relative(root, p) for p in (root / ARCHIVE_DIR).iterdir()
               if p.is_file() and 'close-history' in p.name}
    if listed != on_disk:
        problems.append(f'清单未覆盖全部账本: 缺 {sorted(on_disk - listed)} / 多 {sorted(listed - on_disk)}')

    currents = [l for l in manifest['ledgers'] if l['role'] == 'current']
    if len(currents) != 1:
        problems.append(f'现行账本数量应为 1，实际 {len(currents)}')
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--data-dir', type=Path, default=Path(__file__).resolve().parent / 'data')
    parser.add_argument('--check', action='store_true', help='validate pointer/ledger/metrics drift only')
    parser.add_argument('--current', action='store_true', help='print current ledger JSON')
    args = parser.parse_args()

    root = args.data_dir.parent
    if args.current:
        print(json.dumps(resolve_current(root), ensure_ascii=False, indent=2))
        return 0
    if args.check:
        problems = check(root)
        if problems:
            for problem in problems:
                print(f'ERROR: {problem}')
            return 1
        print('OK: current ledger pointer, rule_version and metrics match')
        return 0

    manifest = build(root)
    write_json_atomic(root / ARCHIVE_DIR / FILENAME, manifest,
                      ensure_ascii=False, indent=1)
    print(f'wrote {ARCHIVE_DIR}/{FILENAME}: '
          f'{len(manifest["ledgers"])} ledgers, current={manifest["current"]["path"]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
