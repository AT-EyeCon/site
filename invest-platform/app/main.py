"""HTTP API and static web app. Run: uvicorn app.main:app (binds 127.0.0.1 by default via run.sh)."""
from __future__ import annotations

import hmac
import json
import os
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import db, portfolio, reports, research
from .compute import backtest
from .data import providers as P

REPORT_CSP = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'"}
WEB = Path(__file__).resolve().parent.parent / "web"
MAX_CSV_BYTES = 1_000_000

app = FastAPI(title="Invest Platform", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.middleware("http")
async def guard(request: Request, call_next):
    token = os.environ.get("APP_TOKEN")
    path = request.url.path
    if token and path.startswith("/api/") and path not in ("/api/health",):
        given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not given:
            from urllib.parse import unquote
            given = unquote(request.cookies.get("invest_token", ""))
        if not hmac.compare_digest(given, token):
            return JSONResponse({"detail": "Unauthorized: send Authorization: Bearer <APP_TOKEN>"}, status_code=401)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers.setdefault("Content-Security-Policy", ("default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                                   "script-src 'self'; connect-src 'self'; frame-ancestors 'none'"))
    return response


def _data_error(e: P.DataError):
    code = {"invalid": 400, "no_data": 404, "not_configured": 503, "unavailable": 502}.get(e.kind, 502)
    raise HTTPException(code, str(e))


@app.get("/api/health")
def health():
    return {"ok": True, "data_mode": P.mode(), "auth": bool(os.environ.get("APP_TOKEN"))}


# ------------------------------------------------------------------ market data

@app.get("/api/quote/{ticker}")
def get_quote(ticker: str):
    try:
        return P.quote(ticker)
    except P.DataError as e:
        _data_error(e)


@app.get("/api/history/{ticker}")
def get_history(ticker: str, years: int = 1):
    try:
        bars, src = P.price_history(ticker, max(1, min(years, 10)))
    except P.DataError as e:
        _data_error(e)
    return {"ticker": ticker.upper(), "bars": bars, "source": src.to_dict()}


@app.get("/api/fundamentals/{ticker}")
def get_fundamentals(ticker: str):
    try:
        return P.fundamentals(ticker)
    except P.DataError as e:
        _data_error(e)


@app.get("/api/news/{ticker}")
def get_news(ticker: str):
    try:
        return P.news(ticker)
    except P.DataError as e:
        _data_error(e)


@app.get("/api/macro")
def get_macro():
    return P.macro_snapshot()


# ------------------------------------------------------------------ watchlists

def _wl(row):
    return {"id": row["id"], "name": row["name"], "tickers": json.loads(row["tickers"])}


@app.get("/api/watchlists")
def list_watchlists():
    if not db.rows("SELECT id FROM watchlists"):
        db.execute("INSERT INTO watchlists(name,tickers) VALUES(?,?)", ("Default", json.dumps(["SPY", "QQQ", "AAPL", "MSFT"])))
    return [_wl(r) for r in db.rows("SELECT * FROM watchlists ORDER BY id")]


@app.post("/api/watchlists")
def create_watchlist(body: dict = Body(...)):
    name = (body.get("name") or "").strip()[:60]
    if not name:
        raise HTTPException(400, "name is required")
    try:
        tickers = [P.clean_ticker(t) for t in body.get("tickers", [])]
    except P.DataError as e:
        _data_error(e)
    if db.one("SELECT id FROM watchlists WHERE name=?", (name,)):
        raise HTTPException(409, f"a watchlist named {name} exists")
    wid = db.execute("INSERT INTO watchlists(name,tickers) VALUES(?,?)", (name, json.dumps(tickers)))
    return _wl(db.one("SELECT * FROM watchlists WHERE id=?", (wid,)))


@app.put("/api/watchlists/{wid}")
def update_watchlist(wid: int, body: dict = Body(...)):
    row = db.one("SELECT * FROM watchlists WHERE id=?", (wid,))
    if not row:
        raise HTTPException(404, "no such watchlist")
    try:
        tickers = list(dict.fromkeys(P.clean_ticker(t) for t in body.get("tickers", [])))
    except P.DataError as e:
        _data_error(e)
    db.execute("UPDATE watchlists SET tickers=? WHERE id=?", (json.dumps(tickers), wid))
    return _wl(db.one("SELECT * FROM watchlists WHERE id=?", (wid,)))


@app.delete("/api/watchlists/{wid}")
def delete_watchlist(wid: int):
    db.execute("DELETE FROM watchlists WHERE id=?", (wid,))
    return {"deleted": wid}


@app.get("/api/watchlists/{wid}/quotes")
def watchlist_quotes(wid: int):
    row = db.one("SELECT * FROM watchlists WHERE id=?", (wid,))
    if not row:
        raise HTTPException(404, "no such watchlist")
    out = []
    for t in json.loads(row["tickers"]):
        try:
            out.append(P.quote(t))
        except P.DataError as e:
            out.append({"ticker": t, "error": str(e)})
    return out


# ------------------------------------------------------------------ research

@app.post("/api/research")
def run_research(body: dict = Body(...)):
    ticker, mode = body.get("ticker", ""), body.get("mode", "evidence")
    try:
        if mode == "agents":
            try:
                result = research.run_agents(ticker, body.get("date"))
            except PermissionError as e:
                raise HTTPException(402, str(e))
            except RuntimeError as e:
                raise HTTPException(503, str(e))
        else:
            result = research.evidence_brief(ticker, body.get("benchmark", "SPY"))
    except P.DataError as e:
        _data_error(e)
    rid = research.save_run(result)
    if mode == "agents":
        u = result["usage"]
        deep = result["models"]["deep"]
        if u["measured"]:
            research.record_spend(rid, result["provider"], deep, u["input_tokens"], u["output_tokens"], False)
        else:
            research.record_spend(rid, result["provider"], deep, research.EST_TOKENS["input"], research.EST_TOKENS["output"], True)
    result["id"] = rid
    return result


@app.get("/api/research")
def research_history():
    return research.list_runs()


@app.get("/api/research/{rid}")
def research_get(rid: int):
    r = research.get_run(rid)
    if not r:
        raise HTTPException(404, "no such research run")
    return r


@app.get("/api/research/{rid}/export")
def research_export(rid: int, format: str = "md"):
    r = research.get_run(rid)
    if not r:
        raise HTTPException(404, "no such research run")
    md = reports.research_markdown(r)
    name = f"research-{r['ticker']}-{r.get('as_of')}"
    if format == "html":
        return HTMLResponse(reports.markdown_to_html(md, f"Research: {r['ticker']}"),
                            headers={"Content-Disposition": f'attachment; filename="{name}.html"', **REPORT_CSP})
    return PlainTextResponse(md, media_type="text/markdown", headers={"Content-Disposition": f'attachment; filename="{name}.md"'})


@app.get("/api/engine")
def engine_status():
    return {"agents": research.agents_available(), "budget": research.check_budget(
        db.get_setting("deep_model", os.environ.get("TRADINGAGENTS_DEEP_THINK_LLM", "claude-opus-5-5")))}


# ------------------------------------------------------------------ portfolio

@app.post("/api/portfolio/import")
async def import_portfolio(file: UploadFile = File(...)):
    raw = await file.read(MAX_CSV_BYTES + 1)
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(413, "CSV is larger than 1 MB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    holdings, problems = portfolio.parse_holdings_csv(text)
    if holdings:
        portfolio.save_holdings(holdings)
    return {"imported": len(holdings), "holdings": holdings, "problems": problems}


@app.get("/api/portfolio")
def get_portfolio(benchmark: str = "SPY"):
    hs = db.rows("SELECT ticker, shares, cost_basis FROM holdings ORDER BY ticker")
    return portfolio.analyze(hs, benchmark)


# ------------------------------------------------------------------ backtest

@app.post("/api/backtest")
def run_backtest(body: dict = Body(...)):
    try:
        bars, src = P.price_history(body.get("ticker", ""), int(body.get("years", 10)))
        bench, bsrc = P.price_history(body.get("benchmark", "SPY"), int(body.get("years", 10)))
    except P.DataError as e:
        _data_error(e)
    costs = backtest.Costs(float(body.get("commission_bps", 1.0)), float(body.get("slippage_bps", 5.0)))
    params = {k: float(v) if "." in str(v) else int(v) for k, v in (body.get("params") or {}).items()}
    try:
        out = backtest.run(bars, bench, body.get("strategy", "sma_cross"), params, costs, body.get("split_date"),
                           data_kind="demo" if "demo" in (src.kind, bsrc.kind) else "verified")
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    out["sources"] = [src.to_dict(), bsrc.to_dict()]
    return out


@app.get("/api/backtest/strategies")
def strategies():
    return [{"id": k, "label": v[1]} for k, v in backtest.STRATEGIES.items()]


# ------------------------------------------------------------------ paper trading

@app.get("/api/paper")
def paper():
    return portfolio.paper_account()


@app.post("/api/paper/order")
def paper_order(body: dict = Body(...)):
    try:
        return portfolio.paper_order(body.get("ticker", ""), body.get("side", ""), float(body.get("shares", 0)))
    except P.DataError as e:
        _data_error(e)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/paper/reset")
def paper_reset(body: dict = Body(default={})):
    portfolio.paper_reset(cash=float(body.get("cash", 100_000)))
    return portfolio.paper_account()


# ------------------------------------------------------------------ journal

@app.get("/api/journal")
def journal(benchmark: str = "SPY"):
    return portfolio.journal_performance(benchmark)


@app.post("/api/journal")
def journal_add(body: dict = Body(...)):
    try:
        jid = portfolio.journal_add(body.get("ticker", ""), body.get("rating", ""), body.get("thesis", ""),
                                    body.get("confidence"), int(body.get("horizon_days", 90)), body.get("decided_on"),
                                    body.get("origin", "manual"), body.get("research_id"))
    except P.DataError as e:
        _data_error(e)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    return {"id": jid}


@app.delete("/api/journal/{jid}")
def journal_delete(jid: int):
    db.execute("DELETE FROM journal WHERE id=?", (jid,))
    return {"deleted": jid}


# ------------------------------------------------------------------ reports & settings

@app.get("/api/reports")
def list_reports():
    return db.rows("SELECT id,title,kind,created_at FROM reports ORDER BY id DESC LIMIT 100")


@app.get("/api/reports/{rid}")
def get_report(rid: int, format: str = "json"):
    r = db.one("SELECT * FROM reports WHERE id=?", (rid,))
    if not r:
        raise HTTPException(404, "no such report")
    if format == "md":
        return PlainTextResponse(r["markdown"], media_type="text/markdown")
    if format == "html":
        return HTMLResponse(reports.markdown_to_html(r["markdown"], r["title"]), headers=REPORT_CSP)
    return r


@app.post("/api/reports/scheduled")
def scheduled(body: dict = Body(default={})):
    try:
        return reports.scheduled_watchlist_report(body.get("watchlist", "Default"))
    except ValueError as e:
        raise HTTPException(404, str(e))


SETTINGS_KEYS = {"monthly_cap_usd": float, "per_run_cap_usd": float, "llm_provider": str, "deep_model": str, "quick_model": str}


@app.get("/api/settings")
def get_settings():
    out = {k: db.get_setting(k) for k in SETTINGS_KEYS}
    out.update(research.budget_settings())
    out["month_spend_usd"] = research.month_spend()
    out["keys_present"] = {k: bool(os.environ.get(k)) for k in
                           ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "DEEPSEEK_API_KEY", "OPENROUTER_API_KEY", "SEC_USER_AGENT")}
    return out


@app.put("/api/settings")
def put_settings(body: dict = Body(...)):
    for k, v in body.items():
        if k not in SETTINGS_KEYS:
            raise HTTPException(400, f"unknown setting {k}")
        try:
            v = SETTINGS_KEYS[k](v)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{k} has the wrong type")
        if isinstance(v, float) and not (0 <= v <= 10_000):
            raise HTTPException(400, f"{k} must be between 0 and 10000")
        if k == "llm_provider" and v not in ("anthropic", "openai", "google", "deepseek", "openrouter"):
            raise HTTPException(400, "unsupported provider")
        db.set_setting(k, v)
    return get_settings()


# ------------------------------------------------------------------ static web app

app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
