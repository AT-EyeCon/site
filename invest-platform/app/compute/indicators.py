"""Technical indicators over a list of closes (oldest first). Each returns a list the same
length as its input, with None where there is not yet enough history. Value at index t uses
only inputs at indexes <= t, so they are safe to use in backtests."""
from __future__ import annotations


def sma(xs: list[float], n: int) -> list[float | None]:
    out, s = [], 0.0
    for i, x in enumerate(xs):
        s += x
        if i >= n:
            s -= xs[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def ema(xs: list[float], n: int) -> list[float | None]:
    out: list[float | None] = []
    k, prev = 2 / (n + 1), None
    for i, x in enumerate(xs):
        if i < n - 1:
            out.append(None)
            continue
        prev = sum(xs[i - n + 1:i + 1]) / n if prev is None else x * k + prev * (1 - k)
        out.append(prev)
    return out


def rsi(xs: list[float], n: int = 14) -> list[float | None]:
    """Wilder's RSI."""
    out: list[float | None] = [None] * len(xs)
    if len(xs) <= n:
        return out
    gains = [max(xs[i] - xs[i - 1], 0) for i in range(1, len(xs))]
    losses = [max(xs[i - 1] - xs[i], 0) for i in range(1, len(xs))]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for i in range(n, len(xs)):
        if i > n:
            ag = (ag * (n - 1) + gains[i - 1]) / n
            al = (al * (n - 1) + losses[i - 1]) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def macd(xs: list[float], fast=12, slow=26, signal=9):
    f, s = ema(xs, fast), ema(xs, slow)
    line = [a - b if a is not None and b is not None else None for a, b in zip(f, s)]
    start = next((i for i, v in enumerate(line) if v is not None), len(line))
    sig_part = ema([v for v in line[start:]], signal) if start < len(line) else []
    sig = [None] * start + sig_part
    hist = [a - b if a is not None and b is not None else None for a, b in zip(line, sig)]
    return line, sig, hist


def bollinger(xs: list[float], n=20, k=2.0):
    mid = sma(xs, n)
    up, lo = [], []
    for i, m in enumerate(mid):
        if m is None:
            up.append(None)
            lo.append(None)
            continue
        w = xs[i - n + 1:i + 1]
        sd = (sum((x - m) ** 2 for x in w) / n) ** 0.5
        up.append(m + k * sd)
        lo.append(m - k * sd)
    return mid, up, lo


def atr(bars: list[dict], n=14) -> list[float | None]:
    trs = []
    for i, b in enumerate(bars):
        pc = bars[i - 1]["close"] if i else b["close"]
        trs.append(max(b["high"] - b["low"], abs(b["high"] - pc), abs(b["low"] - pc)))
    out: list[float | None] = [None] * len(bars)
    if len(bars) < n:
        return out
    a = sum(trs[:n]) / n
    out[n - 1] = a
    for i in range(n, len(bars)):
        a = (a * (n - 1) + trs[i]) / n
        out[i] = a
    return out


def summary(bars: list[dict]) -> dict:
    """Latest values plus plain-language readings (rules, not predictions)."""
    closes = [b["adj_close"] for b in bars]
    last = closes[-1]
    s20, s50, s200 = sma(closes, 20)[-1], sma(closes, 50)[-1], sma(closes, 200)[-1]
    r = rsi(closes)[-1]
    m, sig, _ = macd(closes)
    mid, up, lo = bollinger(closes)
    a = atr(bars)[-1]
    window = bars[-252:]
    hi52, lo52 = max(b["high"] for b in window), min(b["low"] for b in window)
    readings = []
    if s200 is not None:
        readings.append(("above" if last > s200 else "below") + " its 200-day average (long-term trend "
                        + ("up" if last > s200 else "down") + ")")
    if s50 is not None and s200 is not None:
        readings.append("50-day average is " + ("above" if s50 > s200 else "below") + " the 200-day average")
    if r is not None:
        readings.append(f"RSI {r:.0f}: " + ("overbought zone (above 70)" if r > 70 else "oversold zone (below 30)" if r < 30 else "neutral range (30 to 70)"))
    if m[-1] is not None and sig[-1] is not None:
        readings.append("MACD is " + ("above" if m[-1] > sig[-1] else "below") + " its signal line (momentum "
                        + ("positive" if m[-1] > sig[-1] else "negative") + ")")
    return {"last": last, "sma20": s20, "sma50": s50, "sma200": s200, "rsi14": r, "macd": m[-1], "macd_signal": sig[-1],
            "bb_upper": up[-1], "bb_lower": lo[-1], "atr14": a, "high_52w": hi52, "low_52w": lo52,
            "pct_from_52w_high": (last / hi52 - 1) * 100, "readings": readings}
