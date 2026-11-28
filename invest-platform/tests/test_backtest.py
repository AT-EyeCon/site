import pytest

from app.compute import backtest as bt
from app.data.providers import demo_bars


def bars_from(closes):
    return [{"date": f"2020-01-{i+1:02d}" if i < 28 else f"d{i:05d}", "open": c, "high": c, "low": c, "close": c,
             "adj_close": c, "volume": 1} for i, c in enumerate(closes)]


def test_signal_executes_next_open_not_same_day():
    closes = [10.0] * 5 + [20.0] * 5
    bars = bars_from(closes)
    bars[5]["open"] = 15.0  # day 5 gaps up; a same-day fill would use 10 or 20
    seen = []

    def spy_strategy(cl, **_):
        seen.append(len(cl))
        return int(len(cl) >= 5)  # want to be long from the 5th close (index 4)

    bt.STRATEGIES["_test"] = (spy_strategy, "test")
    try:
        out = bt.simulate(bars, "_test", costs=bt.Costs(0, 0))
    finally:
        del bt.STRATEGIES["_test"]
    assert seen == list(range(1, 11)), "strategy must only ever see history up to the current bar"
    assert out["trades"][0]["date"] == bars[5]["date"] and out["trades"][0]["price"] == 15.0


def test_future_prices_do_not_change_past_decisions():
    bars, _ = demo_bars("ZZZ", 3)
    a = bt.simulate(bars, "sma_cross", {"fast": 20, "slow": 50})
    shocked = [dict(b) for b in bars]
    for b in shocked[500:]:
        for k in ("open", "high", "low", "close", "adj_close"):
            b[k] *= 0.3
    b2 = bt.simulate(shocked, "sma_cross", {"fast": 20, "slow": 50})
    assert a["targets"][:500] == b2["targets"][:500]
    assert a["equity"][:500] == b2["equity"][:500]


def test_costs_reduce_returns():
    bars, _ = demo_bars("COST", 3)
    free = bt.simulate(bars, "sma_cross", {"fast": 10, "slow": 30}, bt.Costs(0, 0))
    paid = bt.simulate(bars, "sma_cross", {"fast": 10, "slow": 30}, bt.Costs(10, 20))
    assert len(free["trades"]) > 2
    assert paid["equity"][-1] < free["equity"][-1]
    assert paid["costs_paid"] > 0 and free["costs_paid"] == 0


def test_run_reports_benchmark_split_and_warnings():
    a, _ = demo_bars("AAA", 5)
    b, _ = demo_bars("SPY", 5)
    out = bt.run(a, b, "sma_cross", {"fast": 50, "slow": 200}, split_date="2025-01-02", data_kind="demo")
    assert out["benchmark_metrics"]["total_return"] != 0
    assert out["in_sample"]["end"] < out["out_of_sample"]["start"]
    assert out["warnings"][0].startswith("DEMO DATA")
    assert any("Survivorship" in w for w in out["warnings"])
    assert len(out["equity_curve"]) == out["days"]


def test_buy_hold_matches_price_change_minus_costs():
    closes = [100.0 + i for i in range(100)]
    bars = bars_from(closes)
    out = bt.simulate(bars, "buy_hold", costs=bt.Costs(0, 0))
    # decides at close 0, buys at open of day 1 (=101), holds to close 99 (=199)
    assert out["equity"][-1] == pytest.approx(10_000 * 199 / 101)


def test_unknown_strategy_rejected():
    a, _ = demo_bars("AAA", 1)
    with pytest.raises(ValueError):
        bt.run(a, a, "martingale")
