from __future__ import annotations

from fastapi.testclient import TestClient

import app.auth as auth_module
from app.config import Settings
from app.main import create_app
from app.store import InMemoryStore

from tests.conftest import make_settings


def _verifier_for(tokens: dict[str, str]):
    def verify(token: str) -> str:
        if token not in tokens:
            raise ValueError("unknown token")
        return tokens[token]

    return verify


def _txn(key: str) -> dict:
    return {
        "idempotency_key": key,
        "date": "2025-04-01",
        "description": "UPI/AMAZON PAY",
        "merchant": "Amazon",
        "reference": "UTR123456789",
        "amount_paise": -125000,
        "direction": "debit",
    }


def test_firebase_mode_rejects_missing_or_invalid_token_with_401():
    settings = make_settings(auth_mode="firebase")
    verifier = _verifier_for({"good-token": "uid-alice"})
    store = InMemoryStore()
    app = create_app(settings, store=store, token_verifier=verifier)
    with TestClient(app) as client:
        missing = client.get("/transactions")
        assert missing.status_code == 401
        assert missing.headers.get("www-authenticate") == "Bearer"
        assert missing.json()["detail"]["code"] == "unauthorized"

        malformed = client.get(
            "/transactions", headers={"Authorization": "Token good-token"}
        )
        assert malformed.status_code == 401

        invalid = client.get(
            "/transactions", headers={"Authorization": "Bearer bad-token"}
        )
        assert invalid.status_code == 401

        upload = client.post(
            "/statements/upload",
            headers={"Authorization": "Bearer bad-token"},
            files={"file": ("statement.csv", b"Date,Narration\n", "text/csv")},
        )
        assert upload.status_code == 401

        sync = client.post(
            "/sync/transactions",
            json={"user_id": "alice", "transactions": [_txn("idem-1")]},
        )
        assert sync.status_code == 401

        # Health remains public for Cloud Run probes.
        assert client.get("/health").status_code == 200


def test_firebase_mode_accepts_valid_token_and_binds_data_to_uid():
    settings = make_settings(auth_mode="firebase")
    verifier = _verifier_for(
        {"alice-token": "uid-alice", "bob-token": "uid-bob"}
    )
    store = InMemoryStore()
    app = create_app(settings, store=store, token_verifier=verifier)
    with TestClient(app) as client:
        alice_headers = {"Authorization": "Bearer alice-token"}
        bob_headers = {"Authorization": "Bearer bob-token"}

        # Missing body user_id is allowed in firebase mode; uid comes from token.
        synced = client.post(
            "/sync/transactions",
            headers=alice_headers,
            json={"transactions": [_txn("idem-alice")]},
        )
        assert synced.status_code == 200
        assert synced.json()["user_id"] == "uid-alice"
        assert synced.json()["transactions"][0]["user_id"] == "uid-alice"

        # Attempting to spoof another user_id is ignored in favor of the token uid.
        spoofed = client.post(
            "/sync/transactions",
            headers=alice_headers,
            json={"user_id": "victim", "transactions": [_txn("idem-spoof")]},
        )
        assert spoofed.status_code == 200
        assert spoofed.json()["user_id"] == "uid-alice"

        listed = client.get(
            "/transactions",
            headers=alice_headers,
            params={"user_id": "victim"},
        )
        assert listed.status_code == 200
        body = listed.json()
        assert body["user_id"] == "uid-alice"
        assert body["count"] == 2
        assert all(txn["user_id"] == "uid-alice" for txn in body["transactions"])

        bob_listed = client.get("/transactions", headers=bob_headers)
        assert bob_listed.status_code == 200
        assert bob_listed.json()["user_id"] == "uid-bob"
        assert bob_listed.json()["count"] == 0

        deleted = client.delete(
            "/user/data",
            headers=alice_headers,
            params={"user_id": "victim"},
        )
        assert deleted.status_code == 200
        assert deleted.json()["user_id"] == "uid-alice"
        assert deleted.json()["transactions_deleted"] == 2


def test_firebase_mode_uses_default_firebase_verifier(monkeypatch):
    settings = make_settings(auth_mode="firebase")
    store = InMemoryStore()
    app = create_app(settings, store=store)

    def fake_verify(token: str, **_: object) -> str:
        if token != "firebase-token":
            raise auth_module.AuthenticationError("invalid")
        return "uid-from-firebase"

    monkeypatch.setattr(auth_module, "verify_firebase_token", fake_verify)
    with TestClient(app) as client:
        assert client.get("/transactions").status_code == 401
        ok = client.get(
            "/transactions",
            headers={"Authorization": "Bearer firebase-token"},
        )
        assert ok.status_code == 200
        assert ok.json()["user_id"] == "uid-from-firebase"


def test_dev_mode_allows_requests_without_token():
    settings = make_settings(auth_mode="dev")
    app = create_app(settings, store=InMemoryStore())
    with TestClient(app) as client:
        response = client.get("/transactions", params={"user_id": "alice"})
        assert response.status_code == 200
        assert response.json()["user_id"] == "alice"


def test_settings_reads_cloud_modes_from_env(monkeypatch):
    monkeypatch.setenv("AUTH_MODE", "firebase")
    monkeypatch.setenv("STORAGE_BACKEND", "firestore")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "demo-project")
    monkeypatch.setenv("SQLITE_PATH", "/tmp/test.db")
    settings = Settings.from_env()
    assert settings.auth_mode == "firebase"
    assert settings.storage_backend == "firestore"
    assert settings.firebase_project_id == "demo-project"
    assert settings.sqlite_path == "/tmp/test.db"
