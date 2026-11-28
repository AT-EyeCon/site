# CLAUDE.md — invest-platform

Personal investment research web app. Python 3.13 + FastAPI + SQLite; vanilla JS front end in `web/`.

## Commands
- Setup: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
- Run (demo data): `INVEST_DATA=demo ./run.sh` → http://127.0.0.1:8000
- Unit/API tests: `.venv/bin/python -m pytest -q` (offline; network calls fail the test)
- Browser + accessibility tests: `scripts/e2e.sh` (needs Node + Playwright; installs axe-core in tests/e2e)

## Non-negotiable rules
1. Every number shown to the user carries a `Source` (app/sourced.py). No source, no display.
2. AI text is never merged into verified facts; it is labelled "AI-generated interpretation".
3. Live mode never falls back to demo data silently. Demo data is bannered everywhere.
4. Backtests: strategies only see `closes[:t+1]`; fills at next open; costs on every fill. Keep the
   look-ahead tests in tests/test_backtest.py passing.
5. Accessibility: WCAG 2.2 AA. No colour-only meaning (write "up/down" + arrow). Every chart needs
   `lineChart()`'s summary + data table. No inline `style=` or inline script (CSP blocks them).
   New pages: add them to tests/e2e/a11y.test.js so axe scans them in both themes.
6. Paper trading only. Never add broker order routing.
7. Never claim a feature works unless a test or a recorded manual run shows it. Update
   docs/ROADMAP.md "Known limitations" when something is untested.
8. Keys come from environment variables only; never return them from the API.

## Map
app/data/providers.py (Yahoo, SEC, FRED, Demo) · app/compute/{indicators,risk,backtest}.py ·
app/research.py (evidence brief, AI adapter, budget) · app/portfolio.py (CSV, risk, paper, journal) ·
app/reports.py (exports) · app/main.py (routes) · docs/ (audit, ADRs, roadmap, security, commercial)
