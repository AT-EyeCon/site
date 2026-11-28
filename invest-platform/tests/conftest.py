import os

import pytest


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Each test: its own database, demo data, no network, no auth token."""
    monkeypatch.setenv("INVEST_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("INVEST_DATA", "demo")
    monkeypatch.delenv("APP_TOKEN", raising=False)
    from app import db
    db.reset_connections()

    import httpx

    def no_network(*a, **k):
        raise AssertionError("tests must not touch the network")

    monkeypatch.setattr(httpx, "get", no_network)
    yield
    db.reset_connections()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)
