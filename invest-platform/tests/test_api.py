import pytest

from app import portfolio as pf
from app import research


def test_health(client):
    assert client.get("/api/health").json()["data_mode"] == "demo"


def test_quote_is_labelled_demo(client):
    q = client.get("/api/quote/aapl").json()
    assert q["ticker"] == "AAPL" and q["source"]["kind"] == "demo" and "SYNTHETIC" in q["source"]["note"]


def test_invalid_ticker_400(client):
    assert client.get("/api/quote/bad%20ticker!").status_code == 400


def test_watchlist_crud(client):
    wls = client.get("/api/watchlists").json()
    assert wls[0]["name"] == "Default"
    r = client.post("/api/watchlists", json={"name": "Tech", "tickers": ["nvda", "amd"]}).json()
    assert r["tickers"] == ["NVDA", "AMD"]
    r = client.put(f"/api/watchlists/{r['id']}", json={"tickers": ["NVDA", "NVDA", "INTC"]}).json()
    assert r["tickers"] == ["NVDA", "INTC"]
    assert client.post("/api/watchlists", json={"name": "Tech"}).status_code == 409
    quotes = client.get(f"/api/watchlists/{r['id']}/quotes").json()
    assert [q["ticker"] for q in quotes] == ["NVDA", "INTC"]


def test_evidence_brief_every_point_cites_a_fact(client):
    r = client.post("/api/research", json={"ticker": "MSFT"}).json()
    ids = {f["id"] for f in r["facts"]}
    assert r["mode"] == "evidence" and r["data_kind"] == "demo"
    assert r["bull"] or r["bear"]
    for p in r["bull"] + r["bear"]:
        assert p["cites"] and all(c in ids for c in p["cites"] if c)
    for f in r["facts"]:
        assert f["source"]["kind"] in ("verified", "computed", "demo") and f["source"]["retrieved_at"]
    assert "No AI model" in r["method"]
    assert any("Fundamentals" in g for g in r["gaps"])  # demo mode has no fundamentals; says so


def test_research_export_md_and_html(client):
    rid = client.post("/api/research", json={"ticker": "MSFT"}).json()["id"]
    md = client.get(f"/api/research/{rid}/export?format=md").text
    assert "DEMO DATA" in md and "Verified facts and sources" in md and "Tauric Research" in md
    h = client.get(f"/api/research/{rid}/export?format=html")
    assert "<table>" in h.text and '<th scope="col">' in h.text and "lang=\"en\"" in h.text


def test_html_export_escapes_markup():
    from app.reports import markdown_to_html
    out = markdown_to_html("# T\n\n<script>alert(1)</script> [x](javascript:alert(1))", "t")
    assert "<script>alert" not in out and 'href="javascript' not in out


def test_agents_mode_unavailable_is_explained(client):
    r = client.post("/api/research", json={"ticker": "MSFT", "mode": "agents"})
    assert r.status_code == 503 and "not installed" in r.json()["detail"]


def test_budget_gate_blocks_over_cap(monkeypatch):
    from app import db
    db.set_setting("monthly_cap_usd", 1.0)
    db.set_setting("per_run_cap_usd", 5.0)
    research.record_spend(None, "anthropic", "default", 200_000, 30_000, False)  # ~ $1.05 at default prices
    gate = research.check_budget("default")
    assert not gate["allowed"] and "monthly limit" in gate["reason"]
    db.set_setting("monthly_cap_usd", 100.0)
    db.set_setting("per_run_cap_usd", 0.10)
    gate = research.check_budget("default")
    assert not gate["allowed"] and "per-run limit" in gate["reason"]


CSV = """Symbol,Quantity,Average Cost
AAPL,10,150
MSFT,5,$300.00
AAPL,10,170
bad ticker!,3,1
NVDA,abc,1
TSLA,-2,10
"""


def test_csv_parse_merges_lots_and_reports_problems():
    hs, problems = pf.parse_holdings_csv(CSV)
    by = {h["ticker"]: h for h in hs}
    assert by["AAPL"]["shares"] == 20 and by["AAPL"]["cost_basis"] == pytest.approx(160)
    assert by["MSFT"]["cost_basis"] == 300
    assert len(problems) == 3


def test_csv_missing_columns():
    hs, problems = pf.parse_holdings_csv("name,amount\nfoo,1\n")
    assert not hs and "ticker" in problems[0]


def test_portfolio_import_and_analysis(client):
    r = client.post("/api/portfolio/import", files={"file": ("p.csv", CSV, "text/csv")}).json()
    assert r["imported"] == 2
    a = client.get("/api/portfolio").json()
    assert a["total_value"] > 0
    assert abs(sum(p["weight"] for p in a["positions"]) - 1) < 1e-9
    assert a["risk"]["annual_volatility"] > 0 and a["concentration"]["effective_positions"] >= 1
    assert a["correlations"][0]["a"] in ("AAPL", "MSFT")


def test_paper_trading_cash_and_guards(client):
    acc = client.get("/api/paper").json()
    assert acc["equity"] == 100_000 and "Paper trading only" in acc["notice"]
    o = client.post("/api/paper/order", json={"ticker": "AAPL", "side": "buy", "shares": 10}).json()
    assert o["fill_price"] > o["reference_price"]  # slippage against us
    acc = client.get("/api/paper").json()
    assert acc["account"]["cash"] < 100_000 and acc["positions"][0]["shares"] == 10
    assert client.post("/api/paper/order", json={"ticker": "AAPL", "side": "sell", "shares": 11}).status_code == 400
    assert client.post("/api/paper/order", json={"ticker": "AAPL", "side": "buy", "shares": 10**9}).status_code == 400
    assert client.post("/api/paper/order", json={"ticker": "AAPL", "side": "sell", "shares": 10}).status_code == 200
    acc = client.get("/api/paper").json()
    assert acc["positions"] == [] and acc["equity"] < 100_000  # round trip costs money


def test_journal_requires_thesis_and_scores_without_future_price(client):
    assert client.post("/api/journal", json={"ticker": "AAPL", "rating": "Buy", "thesis": " "}).status_code == 400
    assert client.post("/api/journal", json={"ticker": "AAPL", "rating": "Moon", "thesis": "x"}).status_code == 400
    r = client.post("/api/journal", json={"ticker": "AAPL", "rating": "Buy", "thesis": "Services growth", "decided_on": "2025-06-02",
                                          "horizon_days": 90})
    assert r.status_code == 200
    j = client.get("/api/journal").json()
    e = j["entries"][0]
    assert e["price_source"] and "2025-06-02" >= e["price_source"].split("close ")[1][:10]
    assert e["status"] == "matured" and "return_pct" in e and "benchmark_return_pct" in e
    assert j["scorecard"]["matured_directional"] == 1


def test_backtest_endpoint(client):
    r = client.post("/api/backtest", json={"ticker": "QQQ", "strategy": "sma_cross", "years": 5,
                                           "params": {"fast": 20, "slow": 100}, "split_date": "2025-01-02"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["warnings"][0].startswith("DEMO DATA") and "out_of_sample" in out and out["summary"]


def test_scheduled_report(client):
    client.get("/api/watchlists")
    r = client.post("/api/reports/scheduled", json={"watchlist": "Default"}).json()
    assert "## SPY" in r["markdown"]
    assert client.get(f"/api/reports/{r['id']}?format=html").status_code == 200


def test_settings_validation(client):
    assert client.put("/api/settings", json={"monthly_cap_usd": 25}).json()["monthly_cap_usd"] == 25
    assert client.put("/api/settings", json={"monthly_cap_usd": -1}).status_code == 400
    assert client.put("/api/settings", json={"api_key": "x"}).status_code == 400
    s = client.get("/api/settings").json()
    assert "ANTHROPIC_API_KEY" in s["keys_present"] and all(isinstance(v, bool) for v in s["keys_present"].values())


def test_token_auth(client, monkeypatch):
    monkeypatch.setenv("APP_TOKEN", "s3cret")
    assert client.get("/api/quote/AAPL").status_code == 401
    assert client.get("/api/quote/AAPL", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert client.get("/api/health").status_code == 200


def test_security_headers_and_static(client):
    r = client.get("/")
    assert r.status_code == 200 and "default-src 'self'" in r.headers["content-security-policy"]
