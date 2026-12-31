from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from app.store import InMemoryStore
from tests.conftest import make_settings


def test_dashboard_returns_html(client: TestClient):
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    body = response.text
    assert "FraudShield AI" in body
    assert "<!DOCTYPE html>" in body
    assert "cdn.tailwindcss.com" in body


def test_dashboard_includes_auth_and_endpoint_integrations(client: TestClient):
    body = client.get("/dashboard").text
    for expected in (
        "/analytics/summary",
        "/transactions",
        "/explain",
        "/statements/upload",
        "/user/data",
        "Bearer",
        "Firebase",
        "xlsx",
        "application/pdf",
    ):
        assert expected in body


def test_dashboard_is_public_in_firebase_auth_mode():
    settings = make_settings(auth_mode="firebase")
    app = create_app(
        settings,
        store=InMemoryStore(),
        token_verifier=lambda token: "uid-alice",
    )
    with TestClient(app) as client:
        response = client.get("/dashboard")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert client.get("/transactions").status_code == 401


def test_root_links_to_dashboard(client: TestClient):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["dashboard"] == "/dashboard"
