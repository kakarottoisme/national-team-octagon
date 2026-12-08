"""CFFEX transaction fees for new IC/MO fills; expiry settlement is separate."""
from decimal import Decimal, ROUND_HALF_UP

FEE_POLICY = 'cffex-trades-v1'
FEE_EFFECTIVE_DATE = '2026-12-09'
IC_NORMAL = Decimal('0.000023')
IC_CLOSE_TODAY = Decimal('0.00023')
MO_PER_FILL = 15
LEGACY_MO_PER_FILL = 120


def fee_variant(day):
    return {'fee_policy': FEE_POLICY} if day >= FEE_EFFECTIVE_DATE else {}


def ic_opened_today(state, day):
    book = state.get('ic_day_open', {})
    return dict(book.get('contracts', {})) if book.get('date') == day else {}


def trade_fee(asset, code, qty, price, opened_today, fee_policy=None):
    if fee_policy is None:
        return abs(qty) * (LEGACY_MO_PER_FILL if asset == 'option' else 20 if qty > 0 else 50)
    if fee_policy != FEE_POLICY:
        raise ValueError('unknown IC/MO trade fee policy')
    if asset == 'option':
        return abs(qty) * MO_PER_FILL
    today = min(-qty, opened_today.get(code, 0)) if qty < 0 else 0
    ordinary = abs(qty) - today
    amount = Decimal(str(price)) * 200 * (ordinary * IC_NORMAL + today * IC_CLOSE_TODAY)
    return float(amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def book_ic_fill(opened_today, code, qty):
    """Exchange fee matching: close today's opens first, unrelated to cost FIFO."""
    remaining = max(0, opened_today.get(code, 0) + qty)
    if remaining:
        opened_today[code] = remaining
    else:
        opened_today.pop(code, None)
