"""Isolated forward comparison, in the same atomic packet as its shared inputs."""
import copy
import hashlib
import json

import ic_mo_simulation as sim
from ic_mo_engine import CFG
from ic_mo_fees import fee_variant
from ic_mo_iv import CURRENT_RULE_VERSION

KEY = 'forward_watch'
VERSION = 'ic-mo-forward-4'
# The production book uses the current rule; historical comparators retain their original protection and gross rules.
VARIANTS = {'baseline': {}, 'c95_wait': {'put_cover': .95, 'roll_cover_floor': 0},
            'b01_delta75': {'put_cover': .75, 'roll_cover_floor': 0, 'gross_cap_force_reduce': True},
            'buy30_sell60': {'day_caps': (30, 60), 'put_cover': .75, 'roll_cover_floor': 0, 'gross_cap_force_reduce': True},
            'weak_exit_015': {'day_caps': (30, 60), 'weak_exit': .15, 'put_cover': .75, 'roll_cover_floor': 0, 'gross_cap_force_reduce': True}}
LEGACY_VERSION = 'ic-mo-forward-1'


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def initialize(packet):
    if KEY in packet:
        return False
    main = packet['simulation']
    date = packet['previous_signal']['date']
    if (packet.get('rule_version') != CURRENT_RULE_VERSION or main.get('reviewed_date') != date
            or main['state']['date'] != date or main.get('pending')
            or main.get('asof') != packet['previous_signal']['asof']):
        return False
    fields = ('state', 'before_day', 'preview_executed', 'reviewed_date', 'pending', 'asof')
    seed = copy.deepcopy(main['state'])
    packet[KEY] = {'version': VERSION, 'rule_version': CURRENT_RULE_VERSION,
                   'config_hash': digest(CFG), 'variants_hash': digest(VARIANTS),
                   'seed': {'date': date, 'state': seed, 'sha256': digest(seed),
                            'official': packet['previous_signal']['sources'][0]},
                   'books': {k: {**{f: copy.deepcopy(main.get(f)) for f in fields}, 'events': []} for k in VARIANTS},
                   'days': {}, 'valid_days': 0, 'decision_days': 0,
                   'min_valid_days': 60, 'min_decision_days': 10, 'ready_for_review': False}
    return True


def opening_codes(packet, day):
    watch = packet.get(KEY) or {}
    if watch.get('halted'):
        return set(), False
    pending = [b for b in watch.get('books', {}).values() if b.get('pending') and b['pending']['signal_date'] < day and b.get('open_attempt_day') != day]
    return set().union(*(b['state']['options'].keys() | b['pending']['mo_target'].keys() for b in pending)), bool(pending)


def action_key(trades):
    amounts = {}
    for t in trades:
        if t['tag'] == 'expiry_cash':
            continue
        q = t['quantity']
        k = (t['phase'], t['asset'], t['code'], q > 0)
        amounts[k] = amounts.get(k, 0) + abs(q)
    return amounts


def apply(packet, snap, phase, holdings, published_at):
    original = packet.get(KEY)
    if not original or original.get('halted') or snap['date'] <= original['seed']['date']:
        return False
    day = snap['date']
    existing = original['days'].get(day, {})
    fingerprint = digest(snap)
    if phase in ('preview', 'close') and phase in existing:
        return False
    if phase == 'open' and any(x['snapshot_sha256'] == fingerprint for x in existing.get('open', [])):
        return False
    watch = copy.deepcopy(original)
    try:
        comparison_rule = (packet.get('rolln6_transition') or {}).get('previous_rule') or (packet.get('d_protection_transition') or {}).get('previous_rule', CURRENT_RULE_VERSION)
        if (watch['version'], watch['rule_version'], watch['config_hash'], watch['variants_hash']) != (VERSION, comparison_rule, digest(CFG), digest(VARIANTS)):
            raise ValueError('forward configuration changed; do not mix observation versions')
        row = watch['days'].setdefault(day, {})
        phase_row = {'asof': snap['asof'], 'recorded_at': published_at, 'snapshot_sha256': fingerprint,
                     'sources': snap['sources'], 'prior_volume_date': snap.get('prior_volume_date'),
                     'books': {}}
        if phase == 'preview' and snap.get('delta_kind') != 'implied-intraday':
            raise ValueError('forward preview requires live intraday quotes')
        for name, variant in VARIANTS.items():
            variant = {**variant, **fee_variant(day)}
            book = watch['books'][name]
            start_equity = book['state']['equity']
            entry = {'simulation': book, 'signal_history': []}
            book['events'] = []
            if phase in ('preview', 'close'):
                sim.expire_open_residual(entry, day)
                method = sim.preview if phase == 'preview' else sim.review
                method(entry, snap, holdings, published_at, variant)
            elif book.get('pending'):
                if book['pending']['signal_date'] != snap.get('prior_volume_date'):
                    raise ValueError('forward opening correction does not match the preceding session')
                sim.correct(entry, snap, variant)
            after = book['state']
            trades = [t for e in book.pop('events') for t in e['trades']]
            book['events'] = []
            rec = entry.get(phase, {})
            m = holdings(after, snap) if phase != 'open' or after['date'] == day else None
            phase_row['books'][name] = {'equity': after['equity'], 'cash': after['cash'], 'cumf': after['cumf'],
                                       'ic': after['futures'], 'mo': after['options'], 'trades': trades,
                                       'fees': sum(t['fee'] for t in trades), 'rolling_exits': after.get('rolling_exits', []),
                                       'usage': after.get('option_day_usage'), 'attempts': rec.get('attempts', []),
                                       'close_target': {'ic': rec.get('ic_target'), 'mo': rec.get('mo_target')} if phase == 'close' else None,
                                       'pending': copy.deepcopy(book.get('pending')), 'correction': book.get('correction_status'),
                                       'unfilled_open': book.get('unfilled_open') if book.get('unfilled_open', {}).get('date') == day else None,
                                       'coverage': m['coverage'] if m else None,
                                       'margin12': sum(x['qty']*x['mark']*200*.12 for x in m['ic'] if x['mark'] is not None) if m else None,
                                       'start_equity': start_equity}
        # Frozen comparisons retain their original tail/open execution clock.
        if phase != 'open' and not packet['simulation'].get('accounting'):
            if watch['books']['baseline']['state'] != packet['simulation']['state'] or watch['books']['baseline'].get('pending') != packet['simulation'].get('pending'):
                raise ValueError('forward control diverged from main ledger')
        if phase == 'open':
            phase_row['volume_inputs'] = {k: {f: v.get(f) for f in ('close', 'volume', 'prior_volume', 'quote_time')}
                                          for k, v in snap['options'].items() if v.get('quote_time')}
            phase_row['futures_inputs'] = {k: v.get('close') for k, v in snap['futures'].items()}
            row.setdefault('open', []).append(phase_row)
        else:
            row[phase] = phase_row
        if phase == 'close':
            row['valid'] = bool(row.get('preview'))
            row['reason'] = None if row['valid'] else 'no_shared_live_tail_snapshot'
            actual = row.get('open', []) + ([row['preview']] if row.get('preview') else [])
            acts = {k: action_key([t for r in actual for t in r['books'][k]['trades']]) for k in VARIANTS}
            row['decision_diff'] = row['valid'] and any(acts[k] != acts['baseline'] for k in VARIANTS if k != 'baseline')
            earlier = [d for d in watch['days'] if d < day and 'close' in watch['days'][d]]
            previous = watch['days'][max(earlier)]['close']['books'] if earlier else {k: watch['seed']['state'] for k in VARIANTS}
            for k, result in phase_row['books'].items():
                p = previous[k]
                result['future_pnl'] = result['cumf'] - p['cumf']
                result['put_pnl'] = result['equity'] - p['equity'] - result['future_pnl']
                result['daily_fees'] = result['fees'] + sum(r['books'][k]['fees'] for r in actual)
            watch['valid_days'] += int(row['valid'])
            watch['decision_days'] += int(row['decision_diff'])
            watch['ready_for_review'] = watch['valid_days'] >= watch['min_valid_days'] and watch['decision_days'] >= watch['min_decision_days']
    except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
        original['halted'] = {'date': day, 'phase': phase, 'reason': str(exc)}
        return True  # Do not let candidate-only gaps interrupt the main ledger.
    packet[KEY] = watch
    return True
