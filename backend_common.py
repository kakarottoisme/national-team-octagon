"""Pure ETF parsing shared by live and archive collectors. No network or file I/O."""
from __future__ import annotations

# 每个指数取一个主代码展示，成交额按同指数成分合计。
ETF_GROUPS = (
    ("上证50", ("sh510050",)),
    ("沪深300", ("sh510300", "sh510310", "sh510330", "sz159919")),
    ("中证A500", ("sz159352", "sh563220", "sz159353")),
    ("中证500", ("sh510500", "sz159922", "sh512500", "sh510580")),
    ("中证1000", ("sh512100", "sz159845", "sh560010", "sz159629")),
    ("创业板", ("sz159915", "sz159952", "sz159949", "sz159977")),
    ("科创50", ("sh588000", "sh588080")),
)
# Compatibility alias: primary leg of each group, as before.
ETF_UNIVERSE = tuple((name, codes[0]) for name, codes in ETF_GROUPS)
LARGE_MINUTE_EXCEPTIONS = {"创业板": 3, "科创50": 2}


def parse_minutes(raw: dict, code: str) -> dict:
    """Keep legacy precision and fallback: cumulative yuan -> per-minute 亿元.

    Empty minutes are valid; malformed numeric rows raise as before. Do not turn
    missing records into zero; thresholding happens after group aggregation.
    """
    data = raw["data"]
    previous_amount = 0
    times, prices, amounts = [], [], []
    for text in data["data"]:
        fields = text.split()
        cumulative = float(fields[3])
        times.append(fields[0])
        prices.append(float(fields[1]))
        amounts.append(round((cumulative - previous_amount) / 1e8, 4))
        previous_amount = cumulative
    try:
        previous_close = float(raw["qt"][code][4])
    except Exception:
        previous_close = prices[0] if prices else None
    return {"t": times, "p": prices, "a": amounts, "date": data["date"],
            "pre": previous_close, "amt": round(previous_amount / 1e8, 4)}


def estimated_large_minutes(amounts: list[float], threshold: float = 1) -> float:
    """Legacy threshold proxy; not an institution or fund-flow identification."""
    return round(sum(value for value in amounts if value > threshold), 2)


def large_minute_summary(etfs: dict, *, legacy_uniform=False) -> dict:
    """Per-group strict thresholds; round each group before adding the total.

    The legacy switch is only for validating immutable pre-change observations.
    """
    if any(etfs[code].get("interval_minutes", 1) != 1 for _, code in ETF_UNIVERSE):
        raise ValueError("Large trades require original one-minute data")
    thresholds = {} if legacy_uniform else LARGE_MINUTE_EXCEPTIONS
    values = {name: estimated_large_minutes(etfs[code]['a'], thresholds.get(name, 1))
              for name, code in ETF_UNIVERSE}
    values['合计'] = round(sum(values.values()), 2)
    return values


def quote_direction(raw: dict, code: str, minutes: dict) -> dict:
    """Legacy active-buy estimate: quote outer/inner volume times turnover."""
    quote = (raw.get("qt") or {}).get(code) or []
    outer = inner = price = None
    try:
        outer, inner = int(float(quote[7])), int(float(quote[8]))
    except Exception:
        outer = inner = None
    try:
        price = float(quote[3])
    except Exception:
        price = minutes["p"][-1] if minutes["p"] else None
    net = None
    if outer is not None and inner is not None and (outer + inner) > 0:
        net = round((outer - inner) / (outer + inner) * minutes["amt"], 3)
    return {"ob": outer, "os": inner, "px": price, "net_buy": net}


def iso_market_date(date: str) -> str:
    """Legacy Tencent YYYYMMDD conversion; deliberately no calendar inference."""
    return f"{date[:4]}-{date[4:6]}-{date[6:]}"
