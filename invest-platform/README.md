# Invest Research

A personal, accessible investment research platform. It gathers verified market data, shows where
every number came from, argues the bull and bear case, and lets you test ideas with backtests and
paper trading before any real money moves. An optional AI research committee runs the
[TradingAgents](https://github.com/TauricResearch/TradingAgents) multi-agent engine (Tauric Research,
Apache-2.0).

> Research aid, not investment advice. Paper trading only: nothing here places real orders.

## What it does
| Area | Features |
|---|---|
| Research | Evidence brief per ticker: price, technicals (moving averages, RSI, MACD, Bollinger, ATR), risk (volatility, drawdown, Sharpe, Sortino, beta, VaR), SEC fundamentals, headlines, rules-based **bull vs bear** points each citing its facts. Optional AI committee. Export to Markdown or HTML. |
| Watchlists | Several lists, latest close and daily change with source and date |
| Portfolio | CSV import, weights, concentration flags, portfolio risk, correlations |
| Backtest | Moving-average crossover, RSI reversion, buy-and-hold; costs, slippage, benchmark, out-of-sample split, honesty warnings |
| Paper trading | $100k simulated account, slippage + commission, order history |
| Journal | Record calls with a thesis; scored against SPY over your horizon |
| Reports & macro | Watchlist intelligence report (button or scheduled), FRED macro dashboard |
| Settings | AI provider and models, per-run and monthly spending limits |
| Accessibility | High-contrast dark and light themes, Verdana default, text 80–250%, full keyboard use, screen-reader labels, every chart has a text summary and data table |

## Quick start
```bash
cd invest-platform
cp .env.example .env          # set SEC_USER_AGENT for fundamentals
INVEST_DATA=demo ./run.sh     # synthetic data, works offline
./run.sh                      # live data
```
Open http://127.0.0.1:8000.

Portfolio CSV format (export from most brokers works if it has these columns):
```csv
ticker,shares,cost_basis
VTI,25,210.50
AAPL,10,150
```

### Optional: AI research committee
```bash
.venv/bin/pip install -r requirements-agents.txt   # TradingAgents v0.7.1 (pinned)
export TRADINGAGENTS_LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=...
```
Set models and spending limits under Settings. Runs that would pass a limit are refused before
they start. Not yet verified end-to-end; see `docs/ROADMAP.md`.

### Scheduled reports
```cron
15 18 * * 1-5  cd /path/invest-platform && .venv/bin/python scripts/scheduled_report.py Default
```

## Testing
```bash
.venv/bin/python -m pytest -q   # 42 tests: maths, look-ahead guards, API, providers (offline)
scripts/e2e.sh                  # 75 browser checks: axe WCAG 2.2 AA on every page in both themes,
                                # keyboard flows, skip link, focus, text sizing, phone width
```

## Docs
- `docs/AUDIT.md`: upstream audit (v0.7.1 vs v1.0, costs, risks, licensing)
- `docs/ARCHITECTURE.md`: design and decision records
- `docs/ROADMAP.md`: milestones and known limitations
- `docs/SECURITY.md`, `docs/COMMERCIAL.md`

## Attribution
See `NOTICE`. TradingAgents © Tauric Research, Apache-2.0. Paper: arXiv:2412.20138.
