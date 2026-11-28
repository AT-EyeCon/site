"""Return and risk statistics. Inputs are price lists or aligned return lists, oldest first."""
from __future__ import annotations

import math

TRADING_DAYS = 252


def returns(prices: list[float]) -> list[float]:
    return [prices[i] / prices[i - 1] - 1 for i in range(1, len(prices)) if prices[i - 1]]


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def stdev(xs):
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def max_drawdown(equity: list[float]) -> dict:
    peak, peak_i, mdd, start, end = equity[0], 0, 0.0, 0, 0
    for i, v in enumerate(equity):
        if v > peak:
            peak, peak_i = v, i
        dd = v / peak - 1 if peak else 0
        if dd < mdd:
            mdd, start, end = dd, peak_i, i
    return {"max_drawdown": mdd, "peak_index": start, "trough_index": end}


def cagr(equity: list[float], periods_per_year=TRADING_DAYS) -> float:
    if len(equity) < 2 or equity[0] <= 0 or equity[-1] <= 0:
        return 0.0
    years = (len(equity) - 1) / periods_per_year
    return (equity[-1] / equity[0]) ** (1 / years) - 1 if years > 0 else 0.0


def sharpe(rets: list[float], rf_annual=0.0) -> float:
    ex = [r - rf_annual / TRADING_DAYS for r in rets]
    sd = stdev(ex)
    return mean(ex) / sd * math.sqrt(TRADING_DAYS) if sd else 0.0


def sortino(rets: list[float], rf_annual=0.0) -> float:
    ex = [r - rf_annual / TRADING_DAYS for r in rets]
    downside = [min(0.0, r) for r in ex]
    dd = math.sqrt(sum(d * d for d in downside) / len(downside)) if downside else 0
    return mean(ex) / dd * math.sqrt(TRADING_DAYS) if dd else 0.0


def beta(rets: list[float], bench: list[float]) -> float | None:
    n = min(len(rets), len(bench))
    if n < 20:
        return None
    a, b = rets[-n:], bench[-n:]
    ma, mb = mean(a), mean(b)
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (n - 1)
    var = sum((y - mb) ** 2 for y in b) / (n - 1)
    return cov / var if var else None


def correlation(a: list[float], b: list[float]) -> float | None:
    n = min(len(a), len(b))
    if n < 3:
        return None
    a, b = a[-n:], b[-n:]
    sa, sb = stdev(a), stdev(b)
    if not sa or not sb:
        return None
    ma, mb = mean(a), mean(b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (n - 1) / (sa * sb)


def var_cvar(rets: list[float], level=0.95) -> tuple[float, float]:
    """Historical one-day VaR and CVaR as positive loss fractions."""
    if not rets:
        return 0.0, 0.0
    s = sorted(rets)
    k = max(1, int(len(s) * (1 - level)))
    tail = s[:k]
    return -s[k - 1], -mean(tail)


def profile(prices: list[float], bench_prices: list[float] | None = None, rf_annual=0.0) -> dict:
    r = returns(prices)
    v, cv = var_cvar(r)
    out = {"annual_volatility": stdev(r) * math.sqrt(TRADING_DAYS), "cagr": cagr(prices),
           "sharpe": sharpe(r, rf_annual), "sortino": sortino(r, rf_annual),
           "max_drawdown": max_drawdown(prices)["max_drawdown"], "var_95_1d": v, "cvar_95_1d": cv,
           "observations": len(r)}
    if bench_prices:
        out["beta"] = beta(r, returns(bench_prices))
        out["correlation_to_benchmark"] = correlation(r, returns(bench_prices))
    return out


def align(series: dict[str, list[dict]]) -> tuple[list[str], dict[str, list[float]]]:
    """Intersect bar dates across tickers; return dates and adj closes per ticker on those dates."""
    common = None
    for bars in series.values():
        ds = {b["date"] for b in bars}
        common = ds if common is None else common & ds
    dates = sorted(common or [])
    out = {}
    for t, bars in series.items():
        m = {b["date"]: b["adj_close"] for b in bars}
        out[t] = [m[d] for d in dates]
    return dates, out
