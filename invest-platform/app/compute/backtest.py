"""Long-only daily backtester with guards against the usual ways backtests lie.

Rules the engine enforces (tests in tests/test_backtest.py check them):
1. No look-ahead: the signal for day t is computed from closes[0..t] only (the strategy is handed a
   slice, never the full series), and acts at the NEXT day's open.
2. Costs: every fill pays commission (bps of notional) and slippage (bps against us on the price).
3. Benchmark: the same capital bought-and-held in a benchmark (default SPY), paying the same costs.
4. Out-of-sample: an optional split date; metrics are reported separately before and after it.
   Parameters are not optimised here, so there is no fitting step to leak into the test period.
5. Honesty notes: survivorship (tickers you pick today exist today), demo data, too few trades.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import indicators as ind
from . import risk


# ------------------------------------------------------------------------- strategies
# Each takes closes up to and including today and returns the target exposure: 1 (long) or 0 (cash).

def buy_hold(closes: list[float], **_) -> int:
    return 1


def sma_cross(closes: list[float], fast: int = 50, slow: int = 200, **_) -> int:
    if len(closes) < slow:
        return 0
    return int(sum(closes[-fast:]) / fast > sum(closes[-slow:]) / slow)


def rsi_reversion(closes: list[float], low: float = 30, high: float = 55, period: int = 14, _state=None, **_) -> int:
    """Enter when RSI falls below `low`; exit when it recovers above `high`."""
    r = ind.rsi(closes[-(period * 10):], period)[-1] if len(closes) > period else None
    held = _state.get("held", 0)
    if r is None:
        return held
    if not held and r < low:
        held = 1
    elif held and r > high:
        held = 0
    _state["held"] = held
    return held


STRATEGIES = {
    "buy_hold": (buy_hold, "Buy and hold"),
    "sma_cross": (sma_cross, "Moving-average crossover (long when fast average is above slow average)"),
    "rsi_reversion": (rsi_reversion, "RSI mean reversion (buy oversold, sell on recovery)"),
}


@dataclass
class Costs:
    commission_bps: float = 1.0
    slippage_bps: float = 5.0


def simulate(bars: list[dict], strategy: str, params: dict | None = None, costs: Costs | None = None,
             capital: float = 10_000.0) -> dict:
    fn, _ = STRATEGIES[strategy]
    params, costs = dict(params or {}), costs or Costs()
    closes_all = [b["adj_close"] for b in bars]
    # Adjusted open, so opens and closes are on the same (split/dividend-adjusted) basis.
    opens = [b["open"] * (b["adj_close"] / b["close"]) if b["close"] else b["open"] for b in bars]
    cash, shares, equity, trades, exposure_days, costs_paid = capital, 0.0, [], [], 0, 0.0
    targets, state, pending = [], {}, None
    for t in range(len(bars)):
        # 1) Execute yesterday's decision at today's open.
        if pending is not None:
            px = opens[t]
            if pending == 1 and shares == 0:
                fill = px * (1 + costs.slippage_bps / 1e4)
                commission = cash * costs.commission_bps / 1e4
                shares = (cash - commission) / fill
                costs_paid += commission + shares * (fill - px)
                cash = 0.0
                trades.append({"date": bars[t]["date"], "side": "buy", "price": fill, "shares": shares})
            elif pending == 0 and shares > 0:
                fill = px * (1 - costs.slippage_bps / 1e4)
                gross = shares * fill
                commission = gross * costs.commission_bps / 1e4
                costs_paid += commission + shares * (px - fill)
                cash = gross - commission
                trades.append({"date": bars[t]["date"], "side": "sell", "price": fill, "shares": shares})
                shares = 0.0
            pending = None
        # 2) Mark to market at today's close.
        equity.append(cash + shares * closes_all[t])
        exposure_days += shares > 0
        # 3) Decide using history up to today's close only.
        target = fn(closes_all[:t + 1], _state=state, **params)
        targets.append(target)
        if t + 1 < len(bars) and target != int(shares > 0):
            pending = target
    return {"equity": equity, "trades": trades, "targets": targets, "exposure": exposure_days / len(bars),
            "costs_paid": costs_paid}


def metrics(equity: list[float], rf_annual: float = 0.0) -> dict:
    r = risk.returns(equity)
    return {"total_return": equity[-1] / equity[0] - 1, "cagr": risk.cagr(equity),
            "annual_volatility": risk.stdev(r) * risk.TRADING_DAYS ** 0.5, "sharpe": risk.sharpe(r, rf_annual),
            "sortino": risk.sortino(r, rf_annual), "max_drawdown": risk.max_drawdown(equity)["max_drawdown"]}


def run(bars: list[dict], bench_bars: list[dict], strategy: str, params: dict | None = None,
        costs: Costs | None = None, split_date: str | None = None, rf_annual: float = 0.0,
        data_kind: str = "verified") -> dict:
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy}")
    dates, _ = risk.align({"a": bars, "b": bench_bars})
    if len(dates) < 60:
        raise ValueError("not enough overlapping history with the benchmark (need at least 60 trading days)")
    keep = set(dates)
    a = [b for b in bars if b["date"] in keep]
    b = [x for x in bench_bars if x["date"] in keep]
    costs = costs or Costs()
    strat = simulate(a, strategy, params, costs)
    bench = simulate(b, "buy_hold", {}, costs)
    out = {"strategy": strategy, "strategy_label": STRATEGIES[strategy][1], "params": params or {},
           "costs": {"commission_bps": costs.commission_bps, "slippage_bps": costs.slippage_bps},
           "start": dates[0], "end": dates[-1], "days": len(dates),
           "metrics": metrics(strat["equity"], rf_annual), "benchmark_metrics": metrics(bench["equity"], rf_annual),
           "trades": strat["trades"], "trade_count": len(strat["trades"]), "exposure": strat["exposure"],
           "costs_paid": strat["costs_paid"],
           "equity_curve": [{"date": d, "strategy": e, "benchmark": be} for d, e, be in zip(dates, strat["equity"], bench["equity"])]}
    if split_date and dates[0] < split_date < dates[-1]:
        i = next(k for k, d in enumerate(dates) if d >= split_date)
        if i > 20 and len(dates) - i > 20:
            out["in_sample"] = {"strategy": metrics(strat["equity"][:i], rf_annual), "benchmark": metrics(bench["equity"][:i], rf_annual),
                                "start": dates[0], "end": dates[i - 1]}
            out["out_of_sample"] = {"strategy": metrics(strat["equity"][i:], rf_annual), "benchmark": metrics(bench["equity"][i:], rf_annual),
                                    "start": dates[i], "end": dates[-1]}
    warnings = ["Survivorship bias: you chose a ticker that exists today. Companies that failed or were delisted are "
                "not in this test, which flatters results.",
                "Past performance does not predict future returns. This is a historical simulation, not a forecast."]
    if data_kind == "demo":
        warnings.insert(0, "DEMO DATA: these prices are synthetic. The results say nothing about any real security.")
    if len(strat["trades"]) < 10 and strategy != "buy_hold":
        warnings.append(f"Only {len(strat['trades'])} trades: too few to judge the strategy statistically.")
    if len(dates) < 252 * 3:
        warnings.append("Less than three years of data: results are dominated by one market regime.")
    out["warnings"] = warnings
    m, bm = out["metrics"], out["benchmark_metrics"]
    out["summary"] = (f"{STRATEGIES[strategy][1]} from {dates[0]} to {dates[-1]}: total return {m['total_return']*100:.1f}% "
                      f"versus {bm['total_return']*100:.1f}% for the benchmark. Worst drawdown {m['max_drawdown']*100:.1f}% "
                      f"versus {bm['max_drawdown']*100:.1f}%. {len(strat['trades'])} trades; costs paid "
                      f"{strat['costs_paid']:.2f} on {10_000:,.0f} starting capital.")
    return out
