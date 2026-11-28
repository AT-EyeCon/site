import math

import pytest

from app.compute import indicators as ind
from app.compute import risk


def test_sma_known_values():
    assert ind.sma([1, 2, 3, 4, 5], 3) == [None, None, 2, 3, 4]


def test_ema_seeds_with_sma():
    e = ind.ema([1, 2, 3, 4, 5], 3)
    assert e[:2] == [None, None] and e[2] == 2 and e[3] == pytest.approx(3.0) and e[4] == pytest.approx(4.0)


def test_rsi_extremes():
    up = list(range(1, 40))
    assert ind.rsi(up)[-1] == 100.0
    down = list(range(40, 1, -1))
    assert ind.rsi(down)[-1] == pytest.approx(0.0)


def test_indicators_do_not_look_ahead():
    """Changing future values must not change any past indicator value."""
    xs = [100 + math.sin(i / 5) * 10 + i * 0.1 for i in range(300)]
    ys = xs[:200] + [x * 3 for x in xs[200:]]
    for f in (lambda v: ind.sma(v, 50), lambda v: ind.ema(v, 20), ind.rsi, lambda v: ind.macd(v)[0], lambda v: ind.bollinger(v)[1]):
        a, b = f(xs), f(ys)
        assert a[:200] == b[:200]


def test_max_drawdown():
    assert risk.max_drawdown([100, 120, 60, 90, 130])["max_drawdown"] == pytest.approx(-0.5)


def test_cagr_doubling_over_one_year():
    eq = [100 * 2 ** (i / 252) for i in range(253)]
    assert risk.cagr(eq) == pytest.approx(1.0, rel=1e-6)


def test_beta_of_scaled_series_is_scale():
    b = [0.01 * math.sin(i) for i in range(100)]
    a = [2 * x for x in b]
    assert risk.beta(a, b) == pytest.approx(2.0)


def test_var_cvar_positive_losses():
    rets = [-0.05, -0.04, -0.03, -0.02, -0.01, -0.005] + [0.01] * 94
    v, cv = risk.var_cvar(rets, 0.95)
    assert v > 0 and cv >= v


def test_align_intersects_dates():
    a = [{"date": "2026-01-01", "adj_close": 1}, {"date": "2026-01-02", "adj_close": 2}]
    b = [{"date": "2026-01-02", "adj_close": 5}, {"date": "2026-01-03", "adj_close": 6}]
    dates, px = risk.align({"a": a, "b": b})
    assert dates == ["2026-01-02"] and px == {"a": [2], "b": [5]}
