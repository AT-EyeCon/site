# Roadmap

## Milestone 1: MVP (this commit), verified
Done and covered by tests (42 Python tests + 75 browser checks, see README "Testing"):
- Watchlists; quotes with source + date on every price.
- Research: rules-based evidence brief with cited bull and bear points, technicals, risk, SEC
  fundamentals, headlines with keyword tone, macro gaps listed; Markdown and HTML export.
- AI committee adapter for TradingAgents v0.7.1 with per-run and monthly spending limits.
- Portfolio CSV import (merges lots, reports bad rows), weights, concentration, volatility, drawdown,
  VaR/CVaR, beta, correlations.
- Backtester: 3 strategies, costs, slippage, benchmark, drawdowns, Sharpe/Sortino, out-of-sample split.
- Paper trading with slippage and commission; decision journal scored against SPY.
- Watchlist intelligence report (button or cron script); macro page (FRED).
- Accessibility: WCAG 2.2 AA axe scan clean on every page in both themes; Verdana default; text size
  80–250%; keyboard-only flows; skip link; focus management; chart text summaries + data tables;
  up/down written as words and arrows; phone width with no sideways scroll.

Live-data check performed 2026-11-28: FRED (6 series) and Yahoo (prices, headlines) returned data
through the app; a live MSFT brief and a 10-year SPY backtest ran end to end.

## Known limitations (honest list)
1. **AI committee not run end-to-end.** The adapter is written against v0.7.1's verified signature,
   and the "not installed" path is tested, but no LLM run happened here (no key in this environment).
   First real run: watch for config-key mismatches and confirm token usage is recorded.
2. SEC fundamentals tested with recorded-shape payloads only; live SEC needs `SEC_USER_AGENT`.
3. Yahoo endpoints are unofficial and rate-limited (HTTP 429 seen once during the audit).
4. Headline tone is a keyword count, not sentiment analysis.
5. Macro values are FRED's latest vintage, not point-in-time; do not backtest on them.
6. Portfolio risk uses today's weights over the past window; no sector/asset-class data yet.
7. Backtester is long-only, daily, single-asset; no dividends-as-cash modelling beyond adjusted prices.
8. Journal scoring counts direction vs benchmark only; under 30 matured calls means nothing.
9. Single user; no multi-tenant isolation.

## Milestone 2: make the AI committee real
- Run v0.7.1 with your key on 3 tickers; fix adapter issues; record measured cost per run.
- Inject the verified fact table into the agents' context and require [n] citations in their output;
  flag any number in AI text that does not match a fact.
- Background job queue for AI runs (they take minutes) with progress announcements.
- Rating-quality backtest: reuse v0.7.1 `backtest.py` grid runs, behind the spending gate.

## Milestone 3: depth
- Sector/asset-class exposure (needs a classification source), ETF look-through.
- Point-in-time macro via ALFRED vintages; dividend-aware total-return backtests; walk-forward.
- Email/PDF delivery of scheduled reports; Cloudflare Tunnel + Access deployment guide.

## Milestone 4: commercial readiness (see COMMERCIAL.md)
Licensed data feed, Postgres + tenant isolation, auth, Stripe metering, legal review.
