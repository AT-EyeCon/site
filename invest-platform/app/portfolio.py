"""Portfolio CSV import and risk analysis, paper trading, and the decision journal."""
from __future__ import annotations

import csv
import io
import math
from datetime import date, timedelta

from . import db
from .compute import risk
from .data import providers as P
from .sourced import utcnow

# ------------------------------------------------------------------------------ CSV import

TICKER_COLS = ("ticker", "symbol", "Symbol", "Ticker")
SHARE_COLS = ("shares", "quantity", "Quantity", "Shares", "qty")
COST_COLS = ("cost_basis", "cost basis", "Cost Basis", "average_cost", "avg_cost", "Average Cost")


def parse_holdings_csv(text: str) -> tuple[list[dict], list[str]]:
    """Accepts a header row with ticker/symbol and shares/quantity, optional cost basis per share.
    Returns (holdings, problems). Rows that cannot be read are reported, never guessed."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not reader.fieldnames:
        return [], ["The file is empty or has no header row."]
    fields = {f.strip(): f for f in reader.fieldnames if f}
    lower = {k.lower(): v for k, v in fields.items()}
    tcol = next((lower[c.lower()] for c in TICKER_COLS if c.lower() in lower), None)
    scol = next((lower[c.lower()] for c in SHARE_COLS if c.lower() in lower), None)
    ccol = next((lower[c.lower()] for c in COST_COLS if c.lower() in lower), None)
    if not tcol or not scol:
        return [], [f"Need a 'ticker' (or 'symbol') column and a 'shares' (or 'quantity') column. Found: {', '.join(fields)}."]
    out, problems, merged = [], [], {}
    for n, row in enumerate(reader, start=2):
        raw_t = (row.get(tcol) or "").strip()
        if not raw_t:
            continue
        try:
            t = P.clean_ticker(raw_t)
        except P.DataError:
            problems.append(f"Row {n}: '{raw_t}' is not a ticker; skipped.")
            continue
        try:
            shares = float((row.get(scol) or "").replace(",", ""))
        except ValueError:
            problems.append(f"Row {n}: shares '{row.get(scol)}' is not a number; skipped.")
            continue
        if shares <= 0:
            problems.append(f"Row {n}: {t} has {shares} shares; only long positions are supported, skipped.")
            continue
        cost = None
        if ccol and (row.get(ccol) or "").strip():
            try:
                cost = float(row[ccol].replace("$", "").replace(",", ""))
            except ValueError:
                problems.append(f"Row {n}: cost basis '{row[ccol]}' is not a number; left blank.")
        if t in merged:  # same ticker in two lots: merge with weighted cost
            h = merged[t]
            if h["cost_basis"] is not None and cost is not None:
                h["cost_basis"] = (h["cost_basis"] * h["shares"] + cost * shares) / (h["shares"] + shares)
            else:
                h["cost_basis"] = None
            h["shares"] += shares
        else:
            merged[t] = {"ticker": t, "shares": shares, "cost_basis": cost}
    out = list(merged.values())
    if not out and not problems:
        problems.append("No holdings rows found.")
    return out, problems


def save_holdings(holdings: list[dict]) -> None:
    db.execute("DELETE FROM holdings")
    for h in holdings:
        db.execute("INSERT INTO holdings(ticker,shares,cost_basis,imported_at) VALUES(?,?,?,?)",
                   (h["ticker"], h["shares"], h["cost_basis"], utcnow()))


def analyze(holdings: list[dict], benchmark: str = "SPY") -> dict:
    if not holdings:
        return {"positions": [], "problems": ["No holdings imported yet."]}
    series, sources, problems = {}, {}, []
    for h in holdings:
        try:
            bars, src = P.price_history(h["ticker"], 2)
            series[h["ticker"]], sources[h["ticker"]] = bars, src.to_dict()
        except P.DataError as e:
            problems.append(f"{h['ticker']}: {e}")
    try:
        bbars, bsrc = P.price_history(benchmark, 2)
    except P.DataError as e:
        bbars, bsrc = None, None
        problems.append(f"Benchmark {benchmark}: {e}")
    priced = [h for h in holdings if h["ticker"] in series]
    positions, total = [], 0.0
    for h in priced:
        last = series[h["ticker"]][-1]
        value = h["shares"] * last["close"]
        total += value
        pos = {**h, "price": last["close"], "price_date": last["date"], "value": value, "source": sources[h["ticker"]]}
        if h.get("cost_basis"):
            pos["unrealized_gain"] = (last["close"] - h["cost_basis"]) * h["shares"]
            pos["unrealized_pct"] = (last["close"] / h["cost_basis"] - 1) * 100
        positions.append(pos)
    for p in positions:
        p["weight"] = p["value"] / total if total else 0
    positions.sort(key=lambda p: -p["value"])
    out = {"positions": positions, "total_value": total, "problems": problems, "benchmark": benchmark}
    if not positions:
        return out
    weights = {p["ticker"]: p["weight"] for p in positions}
    hhi = sum(w * w for w in weights.values())
    out["concentration"] = {
        "hhi": hhi, "effective_positions": 1 / hhi if hhi else 0, "largest": positions[0]["ticker"],
        "largest_weight": positions[0]["weight"], "top3_weight": sum(p["weight"] for p in positions[:3]),
        "flags": [f"{p['ticker']} is {p['weight']*100:.1f}% of the portfolio (above 20%)" for p in positions if p["weight"] > 0.20],
    }
    use = dict(series)
    if bbars:
        use["__bench__"] = bbars
    dates, px = risk.align(use)
    if len(dates) > 30:
        rets = {t: risk.returns(px[t]) for t in px}
        n = len(dates) - 1
        port = [sum(weights[t] * rets[t][i] for t in weights) for i in range(n)]
        equity = [1.0]
        for r in port:
            equity.append(equity[-1] * (1 + r))
        v, cv = risk.var_cvar(port)
        out["risk"] = {"window_start": dates[0], "window_end": dates[-1], "annual_volatility": risk.stdev(port) * math.sqrt(252),
                       "max_drawdown": risk.max_drawdown(equity)["max_drawdown"], "var_95_1d": v, "cvar_95_1d": cv,
                       "var_95_1d_dollars": v * total, "sharpe": risk.sharpe(port),
                       "beta": risk.beta(port, rets["__bench__"]) if bbars else None,
                       "note": "Uses today's weights held constant over the window (no rebalancing history)."}
        tick = list(weights)
        out["correlations"] = [{"a": a, "b": b, "correlation": risk.correlation(rets[a], rets[b])}
                               for i, a in enumerate(tick) for b in tick[i + 1:]]
    out["benchmark_source"] = bsrc.to_dict() if bsrc else None
    return out


# ------------------------------------------------------------------------------ paper trading

COMMISSION_BPS, SLIPPAGE_BPS = 1.0, 5.0


def paper_account(account_id: int = 1) -> dict:
    acc = db.one("SELECT * FROM paper_accounts WHERE id=?", (account_id,))
    if not acc:
        db.execute("INSERT INTO paper_accounts(id,name,starting_cash,cash,created_at) VALUES(?,?,?,?,?)",
                   (account_id, "Paper account", 100_000.0, 100_000.0, utcnow()))
        acc = db.one("SELECT * FROM paper_accounts WHERE id=?", (account_id,))
    trades = db.rows("SELECT * FROM paper_trades WHERE account_id=? ORDER BY id", (account_id,))
    pos: dict[str, dict] = {}
    for t in trades:
        p = pos.setdefault(t["ticker"], {"ticker": t["ticker"], "shares": 0.0, "cost": 0.0})
        if t["side"] == "buy":
            p["cost"] += t["shares"] * t["fill_price"] + t["commission"]
            p["shares"] += t["shares"]
        else:
            avg = p["cost"] / p["shares"] if p["shares"] else 0
            p["cost"] -= avg * t["shares"]
            p["shares"] -= t["shares"]
    positions, mv, problems = [], 0.0, []
    for p in pos.values():
        if p["shares"] <= 1e-9:
            continue
        try:
            q = P.quote(p["ticker"])
            value = p["shares"] * q["price"]
            mv += value
            positions.append({**p, "price": q["price"], "price_date": q["date"], "value": value,
                              "unrealized": value - p["cost"], "source": q["source"]})
        except P.DataError as e:
            positions.append({**p, "price": None, "value": None})
            problems.append(f"{p['ticker']}: {e}")
    equity = acc["cash"] + mv
    return {"account": acc, "positions": positions, "market_value": mv, "equity": equity,
            "total_return_pct": (equity / acc["starting_cash"] - 1) * 100, "trades": trades[::-1][:100], "problems": problems,
            "costs": {"commission_bps": COMMISSION_BPS, "slippage_bps": SLIPPAGE_BPS},
            "notice": "Paper trading only. No orders reach any broker. Fills use the last daily close plus slippage."}


def paper_order(ticker: str, side: str, shares: float, account_id: int = 1) -> dict:
    if side not in ("buy", "sell"):
        raise ValueError("side must be buy or sell")
    if not shares or shares <= 0 or not math.isfinite(shares):
        raise ValueError("shares must be a positive number")
    acc = paper_account(account_id)
    q = P.quote(ticker)
    ticker = q["ticker"]
    px = q["price"]
    fill = px * (1 + SLIPPAGE_BPS / 1e4) if side == "buy" else px * (1 - SLIPPAGE_BPS / 1e4)
    commission = shares * fill * COMMISSION_BPS / 1e4
    cash = acc["account"]["cash"]
    if side == "buy":
        need = shares * fill + commission
        if need > cash + 1e-6:
            raise ValueError(f"not enough paper cash: need {need:,.2f}, have {cash:,.2f}")
        cash -= need
    else:
        held = next((p["shares"] for p in acc["positions"] if p["ticker"] == ticker), 0)
        if shares > held + 1e-9:
            raise ValueError(f"cannot sell {shares} {ticker}: paper account holds {held}")
        cash += shares * fill - commission
    db.execute("UPDATE paper_accounts SET cash=? WHERE id=?", (cash, account_id))
    tid = db.execute("INSERT INTO paper_trades(account_id,ticker,side,shares,price,fill_price,commission,source,created_at) "
                     "VALUES(?,?,?,?,?,?,?,?,?)", (account_id, ticker, side, shares, px, fill, commission,
                                                     f"{q['source']['name']} close {q['date']} ({q['source']['kind']})", utcnow()))
    return {"trade_id": tid, "ticker": ticker, "side": side, "shares": shares, "reference_price": px, "fill_price": fill,
            "commission": commission, "price_date": q["date"], "source": q["source"]}


def paper_reset(account_id: int = 1, cash: float = 100_000.0) -> None:
    db.execute("DELETE FROM paper_trades WHERE account_id=?", (account_id,))
    db.execute("DELETE FROM paper_accounts WHERE id=?", (account_id,))
    db.execute("INSERT INTO paper_accounts(id,name,starting_cash,cash,created_at) VALUES(?,?,?,?,?)",
               (account_id, "Paper account", cash, cash, utcnow()))


# ------------------------------------------------------------------------------ journal

RATINGS = ("Buy", "Overweight", "Hold", "Underweight", "Sell")
DIRECTION = {"Buy": 1, "Overweight": 1, "Hold": 0, "Underweight": -1, "Sell": -1}


def journal_add(ticker: str, rating: str, thesis: str, confidence: int | None = None, horizon_days: int = 90,
                decided_on: str | None = None, origin: str = "manual", research_id: int | None = None) -> int:
    ticker = P.clean_ticker(ticker)
    if rating not in RATINGS:
        raise ValueError(f"rating must be one of {', '.join(RATINGS)}")
    if not thesis.strip():
        raise ValueError("a thesis is required: write down why, so it can be checked later")
    decided_on = decided_on or date.today().isoformat()
    price, src = _close_on(ticker, decided_on)
    return db.execute("INSERT INTO journal(ticker,decided_on,rating,thesis,confidence,horizon_days,price_at_decision,price_source,"
                      "origin,research_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (ticker, decided_on, rating, thesis.strip(), confidence, horizon_days, price, src, origin, research_id, utcnow()))


def _close_on(ticker: str, day: str) -> tuple[float | None, str | None]:
    """Close on `day`, or the last session before it. Never a later price."""
    try:
        bars, src = P.price_history(ticker, 5)
    except P.DataError:
        return None, None
    prior = [b for b in bars if b["date"] <= day]
    if not prior:
        return None, None
    return prior[-1]["adj_close"], f"{src.name} adj. close {prior[-1]['date']} ({src.kind})"


def journal_performance(benchmark: str = "SPY") -> dict:
    entries = db.rows("SELECT * FROM journal ORDER BY decided_on DESC, id DESC")
    try:
        bbars, _ = P.price_history(benchmark, 5)
    except P.DataError:
        bbars = None
    scored, out = [], []
    for e in entries:
        row = dict(e)
        try:
            bars, src = P.price_history(e["ticker"], 5)
        except P.DataError as err:
            row["status"] = f"no price data: {err}"
            out.append(row)
            continue
        start = [b for b in bars if b["date"] <= e["decided_on"]]
        if not start:
            row["status"] = "no price on or before the decision date"
            out.append(row)
            continue
        p0 = start[-1]
        horizon_end = (date.fromisoformat(e["decided_on"]) + timedelta(days=e["horizon_days"])).isoformat()
        later = [b for b in bars if b["date"] <= horizon_end]
        p1 = later[-1]
        row["evaluated_through"] = p1["date"]
        row["matured"] = bars[-1]["date"] >= horizon_end
        row["return_pct"] = (p1["adj_close"] / p0["adj_close"] - 1) * 100
        if bbars:
            b0 = [b for b in bbars if b["date"] <= p0["date"]]
            b1 = [b for b in bbars if b["date"] <= p1["date"]]
            if b0 and b1:
                row["benchmark_return_pct"] = (b1[-1]["adj_close"] / b0[-1]["adj_close"] - 1) * 100
                row["excess_pct"] = row["return_pct"] - row["benchmark_return_pct"]
                d = DIRECTION[e["rating"]]
                if d and p1["date"] > p0["date"]:
                    row["correct"] = (row["excess_pct"] > 0) == (d > 0)
                    if row["matured"]:
                        scored.append(row)
        row["status"] = "matured" if row["matured"] else "open"
        row["source"] = src.to_dict()
        out.append(row)
    hits = sum(1 for r in scored if r.get("correct"))
    return {"entries": out, "benchmark": benchmark,
            "scorecard": {"matured_directional": len(scored), "correct": hits,
                          "hit_rate": hits / len(scored) if scored else None,
                          "note": "Correct = a Buy/Overweight beat the benchmark, or a Sell/Underweight lagged it, over the "
                                  "stated horizon. Holds are not scored. Fewer than 30 matured calls is too few to conclude anything."}}
