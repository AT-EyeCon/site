# Upstream audit: TauricResearch/TradingAgents

Audited 2026-11-28 from a fresh clone (`main` at `121265d`, release 1.0.1) and the `v0.7.1` tag
(`c454491`). Findings come from the source, not the README. Nothing upstream was modified.

## 1. Two different products share one name

| | v0.7.1 (Oct 2026), Python | v1.0.x (Nov 2026), TypeScript |
|---|---|---|
| What it is | The paper's architecture as a LangGraph pipeline | A general chat-style research agent (terminal app) |
| Agents | Market, sentiment, news, fundamentals analysts → **bull and bear researchers debate** → research manager → trader → aggressive / conservative / neutral **risk debate** → portfolio manager → 5-tier rating | One main agent that briefs 4 specialists (equity, macro, quant, risk) and loads 16 Markdown "skills" |
| Bull vs bear debate | Yes (`agents/researchers/bull_researcher.py`, `bear_researcher.py`) | **No.** Closest is the `thesis-review` and `scenario-analysis` skills |
| Data | yfinance, Alpha Vantage, FRED, SEC EDGAR, Reddit, StockTwits, Polymarket; no paid key required for the basics | **Tauric API key** needed for fundamentals, filings, news, macro; without it only quotes and price history (Yahoo fallback) and Polymarket work (`src/data/routes.ts`) |
| Models | OpenAI, Anthropic, Google, Azure, Bedrock, DeepSeek, OpenRouter, Ollama-style endpoints | Tauric AI, OpenAI, Anthropic, Google, DeepSeek, OpenRouter, ChatGPT subscription, OpenAI-compatible |
| Backtest | `tradingagents/backtest.py`: runs the graph over a (ticker × date) grid and scores ratings against a benchmark. Explicitly *not* a portfolio simulator | None |
| Integration surface | Python API: `TradingAgentsGraph(config).propagate(ticker, date)` → `(state, rating)` | CLI: `tradingagents -p "question" --json` streams JSON events |
| Upstream support | **Unsupported** ("only the latest release is supported", SECURITY.md) | Supported |

**Answer to "does an earlier release have functionality missing now?"** Yes: the bull/bear debate,
the risk-team debate, the 5-tier rating, a free-data path, and the decision backtester all exist only
in v0.7.1.

**Decision:** this platform builds its own verified-data and compute layer (so it works with no AI
key at all) and uses v0.7.1 as the optional AI engine. See ADR-002 in `ARCHITECTURE.md`.

## 2. Reused vs rebuilt

| Need | Upstream | Here |
|---|---|---|
| Multi-agent research, bull/bear | v0.7.1 graph | **Reused** via adapter (`app/research.py:run_agents`) |
| Market data with provenance | v1.0 `Sourced<T>` pattern | **Re-implemented** in Python (`app/sourced.py`), same idea: every value names its source and date |
| Technicals, risk stats | v1.0 `src/compute/*` (TS) | **Rebuilt** in Python with no-look-ahead tests |
| Trading backtest with costs | None upstream (v0.7.1 scores ratings only) | **New** (`app/compute/backtest.py`) |
| Paper trading, journal, portfolio CSV, watchlists, web UI, budgets | None as a web app (v1.0 has `--limit` caps on time/tokens/steps) | **New** |

## 3. Operating costs (estimates, not measurements)

- Evidence mode: $0 AI cost. Data from free public endpoints.
- AI committee (v0.7.1, 1 debate round): roughly 12 to 30 model calls per run. This app plans with a
  pessimistic 150k input + 25k output tokens per run; at $3 / $15 per million tokens that is about
  **$0.83 per run**. Real usage is recorded from the model responses when the provider reports it.
  Prices in Settings are placeholders: check your provider's current price list.
- Not measured in this environment: no AI run was executed (see ROADMAP, known limitations).

## 4. Security and dependency risks

- v0.7.1 is out of upstream support: security fixes will not be back-ported. Pinned to an exact commit
  in `requirements-agents.txt`; review before upgrading; consider vendoring.
- v0.7.1 pulls a large dependency tree (LangChain, LangGraph, pandas, yfinance, cryptography). Kept
  optional so the core app stays at 4 runtime dependencies.
- LLM agents read untrusted text (news, social posts). Prompt injection can steer an agent's output.
  Mitigation here: AI output is displayed as text only (escaped), never executed, never placed in
  orders; verified facts are shown separately so injected claims are checkable.
- Upstream stores keys in `~/.tauric/tradingagents/credentials.json` (v1.0, owner-readable). This app
  reads keys from environment variables only and never returns them to the browser.

## 5. Licensing and data restrictions

- TradingAgents: **Apache-2.0** (LICENSE, 201 lines, verified). Commercial use and modification allowed
  with the license and NOTICE kept, changes stated. Fonts bundled in v1.0 are OFL (not used here).
- Yahoo Finance endpoints: unofficial, no published API terms for this use; Yahoo's terms restrict
  commercial redistribution. **Personal use only.** A paid licensed feed is required for SaaS.
- SEC EDGAR: public domain US government data; fair-access policy requires a descriptive User-Agent
  with contact details and ≤10 requests/second.
- FRED: free; FRED's terms allow use with attribution, but some series are third-party copyrighted
  (check each series' notes before redistributing commercially).
- Tauric API (v1.0's data): commercial terms not reviewed here; needed only if you adopt v1.0.
