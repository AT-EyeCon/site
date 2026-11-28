# Architecture and decisions

```
Browser (web/: HTML + CSS + vanilla JS, no build)
   │  fetch /api/*  (same origin, CSP self-only)
FastAPI (app/main.py) ── token guard (APP_TOKEN), security headers
   ├─ app/data/providers.py   Yahoo chart+news · SEC EDGAR · FRED · Demo   → every result has a Source
   ├─ app/compute/            indicators · risk · backtest                 → pure functions, tested
   ├─ app/research.py         evidence brief (rules) · AI committee adapter · spending gate
   ├─ app/portfolio.py        CSV import · portfolio risk · paper trading · decision journal
   ├─ app/reports.py          Markdown/HTML export · watchlist intelligence report
   └─ app/db.py               SQLite (one file)
Optional: TradingAgents v0.7.1 (Python package) for the AI committee.
```

## ADR-001: Verified facts and AI interpretation are separate objects
Every number is a `Fact` with a `Source {name, kind, as_of, retrieved_at, url, note}`. `kind` is
`verified`, `computed` or `demo`. AI text is stored in its own fields and labelled "AI-generated
interpretation". The UI and exports never merge them. This is the main defence against hallucinated
figures: a reader can always check an AI claim against the cited table beside it.

## ADR-002: Own data/compute layer; TradingAgents v0.7.1 as an optional engine
v1.0 lacks the bull/bear debate and needs a Tauric key for most data; v0.7.1 has the paper's design
and a free-data path but is unsupported upstream. Owning the data and maths keeps the app useful with
no AI key, testable offline, and independent of either upstream line. The adapter is one function,
so swapping in v1.0 (`tradingagents -p --json`) later is contained.

## ADR-003: Python + FastAPI + SQLite, no front-end build
Same language as the engine; SQLite is enough for one user; vanilla JS keeps the accessibility surface
small and auditable. Revisit for multi-tenant SaaS (Postgres, per-tenant rows).

## ADR-004: Backtest integrity rules are enforced in code and tests
Strategy sees `closes[:t+1]` only; fills at next open; commission + slippage on every fill; same-cost
buy-and-hold benchmark; optional out-of-sample split; warnings for survivorship, demo data, few
trades, short history. Tests mutate future prices and assert past decisions do not change.

## ADR-005: Live mode never silently falls back to demo data
A failed live fetch is an error the user sees. Demo data is only used when `INVEST_DATA=demo`, and is
bannered on every page and in every export.

## ADR-006: Cloudflare where it fits
- Fits now: **Cloudflare Tunnel + Access** to reach the app running at home or on a small VM, with
  login handled by Cloudflare (no open ports). The static `web/` folder could also sit on Pages.
- Not forced: the API needs long-running Python (AI runs take minutes; LangGraph, pandas). Workers'
  CPU/time limits and Python-Workers package limits make that a poor fit today. For SaaS, a container
  host (Fly.io, Cloud Run, Render) for the API + Cloudflare in front (DNS, WAF, Access) + Queues/Cron
  Triggers to kick scheduled reports is the recommended split.

## ADR-007: Secrets from the environment only
API keys are never entered in or returned to the browser. Settings shows only "set / not set".
