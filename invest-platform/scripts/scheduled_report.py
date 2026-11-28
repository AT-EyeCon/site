"""Generate a market-intelligence report for a watchlist. Schedule with cron, e.g. weekdays 6:15pm:
    15 18 * * 1-5  cd /path/invest-platform && .venv/bin/python scripts/scheduled_report.py Default
Writes the report to the database (visible under Reports) and prints its Markdown."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.reports import scheduled_watchlist_report  # noqa: E402

if __name__ == "__main__":
    out = scheduled_watchlist_report(sys.argv[1] if len(sys.argv) > 1 else "Default")
    print(out["markdown"])
