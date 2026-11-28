"""Live-provider parsing, tested against recorded-shape payloads (no network)."""
import httpx
import pytest

from app.data import providers as P


class Resp:
    def __init__(self, status=200, json_data=None, text=""):
        self.status_code, self._json, self.text = status, json_data, text

    def json(self):
        return self._json


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setenv("INVEST_DATA", "live")
    calls = []

    def install(handler):
        def fake_get(url, params=None, headers=None, **_):
            calls.append((url, params, headers))
            return handler(url, params)
        monkeypatch.setattr(httpx, "get", fake_get)
        return calls
    return install


CHART = {"chart": {"result": [{"meta": {"currency": "USD", "exchangeName": "NMS"},
                               "timestamp": [1764201600, 1764288000, 1764374400],
                               "indicators": {"quote": [{"open": [10, 11, None], "high": [11, 12, 13], "low": [9, 10, 11],
                                                         "close": [10.5, 11.5, 12.5], "volume": [100, 200, 300]}],
                                              "adjclose": [{"adjclose": [10.4, 11.4, 12.4]}]}}], "error": None}}


def test_yahoo_chart_parses_and_skips_incomplete_bars(live):
    live(lambda url, p: Resp(json_data=CHART))
    bars, src = P.price_history("aapl", 1)
    assert len(bars) == 2 and bars[-1]["adj_close"] == 11.4
    assert src.kind == "verified" and src.as_of == bars[-1]["date"] and "USD" in src.note


def test_yahoo_rate_limit_is_reported_not_faked(live):
    live(lambda url, p: Resp(status=429))
    with pytest.raises(P.DataError) as e:
        P.price_history("MSFT", 1)
    assert e.value.kind == "unavailable" and "429" in str(e.value)


def test_results_are_cached(live):
    calls = live(lambda url, p: Resp(json_data=CHART))
    P.price_history("AAPL", 1)
    P.price_history("AAPL", 1)
    assert len(calls) == 1


def test_fred_csv(live):
    csv = "observation_date,DGS10\n2025-11-26,4.1\n2025-11-27,.\n2026-11-26,4.3\n"
    live(lambda url, p: Resp(text=csv))
    obs, src = P.fred_series("DGS10")
    assert obs == [{"date": "2025-11-26", "value": 4.1}, {"date": "2026-11-26", "value": 4.3}]
    snap = P.macro_snapshot()
    d = next(s for s in snap["series"] if s["series"] == "DGS10")
    assert d["year_ago"] == 4.1 and "revised" in d["source"]["note"]


def test_sec_requires_user_agent(live, monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    live(lambda url, p: Resp(json_data={}))
    with pytest.raises(P.DataError) as e:
        P.fundamentals("AAPL")
    assert e.value.kind == "not_configured"


def test_sec_company_facts(live, monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Test app test@example.com")
    tickers = {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}
    rev = [{"start": "2023-10-01", "end": "2024-09-28", "val": 100, "form": "10-K", "fp": "FY", "filed": "2024-11-01", "accn": "a1"},
           {"start": "2024-09-29", "end": "2025-09-27", "val": 110, "form": "10-K", "fp": "FY", "filed": "2025-10-31", "accn": "a2"},
           {"start": "2025-06-29", "end": "2025-09-27", "val": 30, "form": "10-Q", "fp": "Q3", "filed": "2025-08-01"}]
    facts = {"entityName": "Apple Inc.", "facts": {"us-gaap": {"Revenues": {"units": {"USD": rev}},
             "Assets": {"units": {"USD": [{"end": "2025-09-27", "val": 500, "form": "10-K", "fp": "FY", "filed": "2025-10-31"}]}}}}}

    def handler(url, p):
        return Resp(json_data=tickers if "company_tickers" in url else facts)
    calls = live(handler)
    f = P.fundamentals("AAPL")
    rev_item = next(i for i in f["items"] if i["label"] == "Revenue")
    assert rev_item["value"] == 110 and rev_item["prior_value"] == 100 and "10-K filed 2025-10-31" in rev_item["source"]["note"]
    assert any(i["label"] == "Total assets" for i in f["items"])
    assert all(h["User-Agent"] == "Test app test@example.com" for _, _, h in calls)


def test_news_and_sentiment(live):
    raw = {"news": [{"title": "Apple beats estimates, shares surge", "publisher": "Wire", "link": "https://x/1", "providerPublishTime": 1764201600},
                    {"title": "Regulator opens probe into Apple", "publisher": "Wire", "link": "https://x/2", "providerPublishTime": 1764201700}]}
    live(lambda url, p: Resp(json_data=raw))
    n = P.news("AAPL")
    assert [i["sentiment"] for i in n["items"]] == [1, -1]
    assert n["items"][0]["source"]["as_of"].startswith("2025-11-27")


def test_demo_bars_are_deterministic_and_labelled():
    a, s = P.demo_bars("XYZ", 1)
    b, _ = P.demo_bars("XYZ", 1)
    assert a == b and s.kind == "demo" and "SYNTHETIC" in s.note
