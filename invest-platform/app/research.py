"""Research runs.

Two modes:
- "evidence" (default, free, deterministic): gathers verified data, computes technicals/risk, and
  derives bull and bear points from explicit rules. Every point cites the fact it rests on. No AI.
- "agents": runs the TradingAgents multi-agent graph (upstream v0.7.1, the paper's architecture:
  analysts -> bull/bear researchers -> trader -> risk debate -> portfolio manager). Its text is
  stored as an AI-generated interpretation, shown next to (never merged into) the verified facts.
  Guarded by the spending limits in `budget`.
"""
from __future__ import annotations

import json
import os
from datetime import date

from . import db
from .compute import indicators as ind
from .compute import risk
from .data import providers as P
from .sourced import Source, utcnow

DISCLAIMER = ("Research aid, not investment advice. Figures are cited to their source and date; "
              "interpretations may be wrong. Past performance does not predict future results.")


# ------------------------------------------------------------------------------------- budget

# USD per million tokens (input, output). Editable in settings; defaults are placeholders to be
# checked against each provider's current price list before relying on them.
DEFAULT_PRICES = {"default": [3.0, 15.0]}
# Upstream v0.7.1 makes roughly 12-30 LLM calls per run with 1 debate round; ~150k in / 25k out is
# a deliberately pessimistic planning figure, replaced by measured usage when the engine reports it.
EST_TOKENS = {"input": 150_000, "output": 25_000}


def budget_settings() -> dict:
    return {"monthly_cap_usd": db.get_setting("monthly_cap_usd", 10.0), "per_run_cap_usd": db.get_setting("per_run_cap_usd", 2.0),
            "prices": db.get_setting("prices", DEFAULT_PRICES)}


def month_spend() -> float:
    month = date.today().strftime("%Y-%m")
    r = db.one("SELECT COALESCE(SUM(cost_usd),0) AS s FROM spend WHERE substr(created_at,1,7)=?", (month,))
    return float(r["s"])


def estimate_cost(model: str) -> float:
    prices = budget_settings()["prices"]
    pin, pout = prices.get(model, prices.get("default", [3.0, 15.0]))
    return EST_TOKENS["input"] / 1e6 * pin + EST_TOKENS["output"] / 1e6 * pout


def check_budget(model: str) -> dict:
    b = budget_settings()
    est, spent = estimate_cost(model), month_spend()
    ok = est <= b["per_run_cap_usd"] and spent + est <= b["monthly_cap_usd"]
    reason = None
    if est > b["per_run_cap_usd"]:
        reason = f"estimated ${est:.2f} is above the per-run limit of ${b['per_run_cap_usd']:.2f}"
    elif spent + est > b["monthly_cap_usd"]:
        reason = f"this month's ${spent:.2f} plus an estimated ${est:.2f} would pass the monthly limit of ${b['monthly_cap_usd']:.2f}"
    return {"allowed": ok, "estimate_usd": est, "month_spend_usd": spent, "reason": reason, **b}


def record_spend(run_id: int | None, provider: str, model: str, tin: int, tout: int, estimated: bool) -> float:
    prices = budget_settings()["prices"]
    pin, pout = prices.get(model, prices.get("default", [3.0, 15.0]))
    cost = tin / 1e6 * pin + tout / 1e6 * pout
    db.execute("INSERT INTO spend(run_id,provider,model,input_tokens,output_tokens,cost_usd,estimated,created_at) VALUES(?,?,?,?,?,?,?,?)",
               (run_id, provider, model, tin, tout, cost, int(estimated), utcnow()))
    return cost


# ------------------------------------------------------------------------------------- evidence brief

def _pct(x):
    return None if x is None else round(x * 100, 2)


def evidence_brief(ticker: str, benchmark: str = "SPY") -> dict:
    ticker = P.clean_ticker(ticker)
    facts, bull, bear, gaps = [], [], [], []

    def cite(label, value, src: dict, unit=None):
        facts.append({"id": len(facts) + 1, "label": label, "value": value, "unit": unit, "source": src})
        return len(facts)

    bars, psrc = P.price_history(ticker, 5)
    src = psrc.to_dict()
    try:
        bbars, bsrc = P.price_history(benchmark, 5)
    except P.DataError as e:
        bbars, bsrc = None, None
        gaps.append(f"Benchmark {benchmark}: {e}")

    last = bars[-1]
    f_price = cite(f"Last close ({last['date']})", round(last["close"], 2), src, "price")
    tech = ind.summary(bars)
    computed = Source("Computed from price history", "computed", as_of=last["date"],
                      note=f"Inputs: {psrc.name} ({psrc.kind})").to_dict()
    f200 = cite("200-day moving average", _r(tech["sma200"]), computed, "price") if tech["sma200"] else None
    f50 = cite("50-day moving average", _r(tech["sma50"]), computed, "price") if tech["sma50"] else None
    frsi = cite("RSI (14-day)", _r(tech["rsi14"], 1), computed) if tech["rsi14"] is not None else None
    f52 = cite("Distance from 52-week high", _r(tech["pct_from_52w_high"], 1), computed, "%")

    if tech["sma200"]:
        (bull if last["adj_close"] > tech["sma200"] else bear).append(
            {"point": "Price is " + ("above" if last["adj_close"] > tech["sma200"] else "below") + " its 200-day average, "
                      "a common sign of a " + ("rising" if last["adj_close"] > tech["sma200"] else "falling") + " long-term trend.",
             "cites": [f_price, f200]})
    if tech["sma50"] and tech["sma200"]:
        (bull if tech["sma50"] > tech["sma200"] else bear).append(
            {"point": "50-day average is " + ("above" if tech["sma50"] > tech["sma200"] else "below") + " the 200-day average.",
             "cites": [f50, f200]})
    if tech["rsi14"] is not None:
        if tech["rsi14"] > 70:
            bear.append({"point": f"RSI {tech['rsi14']:.0f} is in the overbought zone; short-term pullbacks are more common from here.", "cites": [frsi]})
        elif tech["rsi14"] < 30:
            bull.append({"point": f"RSI {tech['rsi14']:.0f} is in the oversold zone; selling may be stretched.", "cites": [frsi]})
    if tech["pct_from_52w_high"] < -25:
        bear.append({"point": f"Trades {abs(tech['pct_from_52w_high']):.0f}% below its 52-week high.", "cites": [f52]})

    closes = [b["adj_close"] for b in bars]
    one_year = closes[-252:]
    bench_year = None
    if bbars:
        dates, px = risk.align({"a": bars[-252:], "b": bbars})
        if len(dates) > 60:
            one_year, bench_year = px["a"], px["b"]
    prof = risk.profile(one_year, bench_year)
    fvol = cite("Annualized volatility (1 year)", _pct(prof["annual_volatility"]), computed, "%")
    fdd = cite("Maximum drawdown (1 year)", _pct(prof["max_drawdown"]), computed, "%")
    fret = cite("1-year total return", _pct(one_year[-1] / one_year[0] - 1), computed, "%")
    fbeta = cite(f"Beta vs {benchmark} (1 year)", _r(prof.get("beta"), 2), computed) if prof.get("beta") is not None else None
    if bench_year:
        bret = bench_year[-1] / bench_year[0] - 1
        fb = cite(f"{benchmark} 1-year total return", _pct(bret), bsrc.to_dict() | {"kind": bsrc.kind}, "%")
        stock_ret = one_year[-1] / one_year[0] - 1
        (bull if stock_ret > bret else bear).append(
            {"point": f"Over the past year it {'beat' if stock_ret > bret else 'lagged'} {benchmark} "
                      f"({stock_ret*100:.1f}% vs {bret*100:.1f}%).", "cites": [fret, fb]})
    if prof["annual_volatility"] > 0.45:
        bear.append({"point": f"High volatility ({prof['annual_volatility']*100:.0f}% a year): large swings in both directions.", "cites": [fvol]})
    if prof["max_drawdown"] < -0.30:
        bear.append({"point": f"Fell {abs(prof['max_drawdown'])*100:.0f}% from a peak within the last year.", "cites": [fdd]})
    if fbeta and prof["beta"] > 1.5:
        bear.append({"point": f"Beta {prof['beta']:.2f}: tends to move more than the market, amplifying market drops.", "cites": [fbeta]})

    # Fundamentals (SEC)
    fund = None
    try:
        fund = P.fundamentals(ticker)
        items = {i["label"]: i for i in fund["items"]}
        if not fund["available"]:
            gaps.append("Fundamentals: no SEC XBRL data (demo mode, ETF, or foreign filer).")
        for label in ("Revenue", "Net income", "Diluted EPS"):
            it = items.get(label)
            if not it:
                continue
            fid = cite(f"{label}, fiscal year ended {it['period_end']}", it["value"], it["source"], it["unit"])
            if it.get("prior_value"):
                growth = it["value"] / it["prior_value"] - 1 if it["prior_value"] > 0 else None
                if growth is not None:
                    fg = cite(f"{label} change vs prior fiscal year", _pct(growth), Source(
                        "Computed from SEC filings", "computed", as_of=it["period_end"]).to_dict(), "%")
                    if growth > 0.05:
                        bull.append({"point": f"{label} grew {growth*100:.1f}% in the latest fiscal year.", "cites": [fid, fg]})
                    elif growth < -0.05:
                        bear.append({"point": f"{label} fell {abs(growth)*100:.1f}% in the latest fiscal year.", "cites": [fid, fg]})
        if items.get("Net income") and items["Net income"]["value"] < 0:
            bear.append({"point": "The company lost money in its latest fiscal year.", "cites": [cite(
                "Net income (latest FY)", items["Net income"]["value"], items["Net income"]["source"], items["Net income"]["unit"])]})
        liab, eq = items.get("Total liabilities"), items.get("Shareholders' equity")
        if liab and eq and eq["value"] > 0:
            ratio = liab["value"] / eq["value"]
            fl = cite("Liabilities to equity", _r(ratio, 2), Source("Computed from SEC filings", "computed", as_of=eq["period_end"]).to_dict())
            if ratio > 3:
                bear.append({"point": f"Liabilities are {ratio:.1f} times equity: a leveraged balance sheet.", "cites": [fl]})
            elif ratio < 1:
                bull.append({"point": f"Liabilities are {ratio:.1f} times equity: a conservatively financed balance sheet.", "cites": [fl]})
    except P.DataError as e:
        gaps.append(f"Fundamentals: {e}")

    # News
    news = None
    try:
        news = P.news(ticker)
        if news["items"]:
            score = sum(n["sentiment"] for n in news["items"])
            fn = cite(f"Headline tone across {len(news['items'])} recent headlines (keyword heuristic)", score, news["source"])
            if score >= 3:
                bull.append({"point": "Recent headlines lean positive (keyword count; read them, it is a crude measure).", "cites": [fn]})
            elif score <= -3:
                bear.append({"point": "Recent headlines lean negative (keyword count; read them, it is a crude measure).", "cites": [fn]})
        else:
            gaps.append("News: none available.")
    except P.DataError as e:
        gaps.append(f"News: {e}")

    macro = None
    try:
        macro = P.macro_snapshot()
        for e in macro["errors"]:
            gaps.append(f"Macro {e['series']}: {e['error']}")
    except P.DataError as e:
        gaps.append(f"Macro: {e}")

    return {
        "ticker": ticker, "mode": "evidence", "as_of": last["date"], "generated_at": utcnow(), "data_kind": psrc.kind,
        "method": "Rules-based evidence brief. Bull and bear points come from fixed, published rules applied to cited data. "
                  "No AI model wrote this.",
        "facts": facts, "bull": bull, "bear": bear, "gaps": gaps, "technicals": tech, "risk": prof,
        "fundamentals": fund, "news": news, "macro": macro, "price_source": src,
        "chart": [{"date": b["date"], "close": b["close"]} for b in bars[-252:]],
        "disclaimer": DISCLAIMER,
    }


def _r(x, n=2):
    return None if x is None else round(x, n)


# ------------------------------------------------------------------------------------- agents mode

def agents_available() -> dict:
    try:
        import tradingagents  # noqa: F401  (upstream v0.7.1, optional install)
        from tradingagents.graph.trading_graph import TradingAgentsGraph  # noqa: F401
    except Exception as e:  # ImportError, or a broken install
        return {"available": False, "reason": f"TradingAgents engine not installed ({e.__class__.__name__}). "
                                               "See README: pip install -r requirements-agents.txt"}
    provider = db.get_setting("llm_provider", os.environ.get("TRADINGAGENTS_LLM_PROVIDER", "anthropic"))
    key_env = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "google": "GOOGLE_API_KEY",
               "deepseek": "DEEPSEEK_API_KEY", "openrouter": "OPENROUTER_API_KEY"}.get(provider)
    if key_env and not os.environ.get(key_env):
        return {"available": False, "reason": f"{key_env} is not set for provider '{provider}'."}
    return {"available": True, "provider": provider}


def run_agents(ticker: str, trade_date: str | None = None) -> dict:
    """Runs upstream TradingAgentsGraph.propagate. Untested end-to-end in CI (needs an LLM key);
    see docs/ROADMAP.md, 'Known limitations'."""
    status = agents_available()
    if not status["available"]:
        raise RuntimeError(status["reason"])
    ticker = P.clean_ticker(ticker)
    provider = status["provider"]
    deep = db.get_setting("deep_model", os.environ.get("TRADINGAGENTS_DEEP_THINK_LLM", "claude-opus-5-5"))
    quick = db.get_setting("quick_model", os.environ.get("TRADINGAGENTS_QUICK_THINK_LLM", "claude-sonnet-5-5"))
    gate = check_budget(deep)
    if not gate["allowed"]:
        raise PermissionError(f"Blocked by spending limit: {gate['reason']}")
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph
    config = {**DEFAULT_CONFIG, "llm_provider": provider, "deep_think_llm": deep, "quick_think_llm": quick,
              "max_debate_rounds": 1, "max_risk_discuss_rounds": 1}
    trade_date = trade_date or date.today().isoformat()
    usage = _usage_counter()
    graph = TradingAgentsGraph(debug=False, config=config, callbacks=[usage])
    state, rating = graph.propagate(ticker, trade_date)
    keys = ["market_report", "sentiment_report", "news_report", "fundamentals_report", "investment_plan",
            "trader_investment_plan", "final_trade_decision"]
    debate = state.get("investment_debate_state") or {}
    result = {"ticker": ticker, "mode": "agents", "as_of": trade_date, "generated_at": utcnow(), "rating": rating,
              "provider": provider, "models": {"deep": deep, "quick": quick},
              "label": "AI-generated interpretation by the TradingAgents multi-agent engine. Check every figure against the "
                       "verified facts in the evidence brief; the models can be wrong.",
              "sections": {k: state.get(k, "") for k in keys},
              "bull_case": debate.get("bull_history", ""), "bear_case": debate.get("bear_history", ""),
              "usage": {"input_tokens": usage.tin, "output_tokens": usage.tout, "measured": usage.measured},
              "evidence": evidence_brief(ticker), "disclaimer": DISCLAIMER}
    return result


def _usage_counter():
    """A LangChain callback that sums token usage reported on model responses."""
    from langchain_core.callbacks import BaseCallbackHandler

    class UsageCounter(BaseCallbackHandler):
        def __init__(self):
            self.tin = self.tout = 0
            self.measured = False

        def on_llm_end(self, response, **_):
            for gens in getattr(response, "generations", []) or []:
                for g in gens:
                    um = getattr(getattr(g, "message", None), "usage_metadata", None) or {}
                    if um:
                        self.measured = True
                        self.tin += um.get("input_tokens", 0)
                        self.tout += um.get("output_tokens", 0)

    return UsageCounter()


# ------------------------------------------------------------------------------------- persistence

def save_run(result: dict) -> int:
    return db.execute("INSERT INTO research_runs(ticker,mode,as_of,result,created_at) VALUES(?,?,?,?,?)",
                      (result["ticker"], result["mode"], result.get("as_of"), json.dumps(result), utcnow()))


def get_run(run_id: int) -> dict | None:
    r = db.one("SELECT * FROM research_runs WHERE id=?", (run_id,))
    if not r:
        return None
    res = json.loads(r["result"])
    res["id"] = r["id"]
    return res


def list_runs(limit=50) -> list[dict]:
    return db.rows("SELECT id,ticker,mode,as_of,created_at FROM research_runs ORDER BY id DESC LIMIT ?", (limit,))
