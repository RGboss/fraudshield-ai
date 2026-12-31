from __future__ import annotations

import base64
import os

import pytest
from fastapi.testclient import TestClient

from app.auth import (
    SESSION_COOKIE_NAME,
    AuthService,
    AuthenticationError,
    hash_password,
    verify_password,
)
from app.config import Settings
from app.encryption import (
    CIPHERTEXT_PREFIX,
    EncryptionError,
    FieldEncryptor,
    decrypt_field,
    encrypt_field,
)
from app.firestore_store import FirestoreStore
from app.main import create_app
from app.store import InMemoryStore

from tests.conftest import make_settings
from tests.test_firestore_store import FakeFirestoreClient


def _client(settings: Settings | None = None, store: InMemoryStore | None = None) -> TestClient:
    active_settings = settings or make_settings(session_cookie_secure=True)
    app = create_app(active_settings, store=store or InMemoryStore())
    return TestClient(app, base_url="https://testserver")


def _txn(key: str = "idem-1") -> dict:
    return {
        "idempotency_key": key,
        "date": "2025-04-01",
        "description": "UPI/AMAZON PAY SECRET",
        "merchant": "Amazon Secret Merchant",
        "reference": "UTR-SECRET-123456789",
        "amount_paise": -125000,
        "direction": "debit",
    }


def test_registration_sets_secure_httponly_samesite_cookie_and_creates_session():
    with _client() as client:
        response = client.post(
            "/auth/register",
            json={"email": "Alice@Example.com", "password": "correct horse battery"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["email"] == "alice@example.com"
        assert body["user_id"].startswith("usr_")
        assert "password" not in str(body).lower()

        set_cookie = response.headers["set-cookie"].lower()
        assert SESSION_COOKIE_NAME in set_cookie
        assert "httponly" in set_cookie
        assert "secure" in set_cookie
        assert "samesite=lax" in set_cookie

        me = client.get("/auth/me")
        assert me.status_code == 200
        assert me.json()["user_id"] == body["user_id"]
        assert me.json()["email"] == "alice@example.com"

        duplicate = client.post(
            "/auth/register",
            json={"email": "alice@example.com", "password": "another password"},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"]["code"] == "email_in_use"


def test_password_hashing_and_registration_validation():
    hashed = hash_password("secret-password")
    assert hashed.startswith("pbkdf2_sha256$")
    assert "secret-password" not in hashed
    assert verify_password("secret-password", hashed) is True
    assert verify_password("wrong-password", hashed) is False

    with _client() as client:
        bad_email = client.post(
            "/auth/register", json={"email": "not-an-email", "password": "password123"}
        )
        assert bad_email.status_code == 400
        assert bad_email.json()["detail"]["code"] == "invalid_email"
        short = client.post(
            "/auth/register", json={"email": "a@b.com", "password": "short"}
        )
        assert short.status_code == 422


def test_register_accepts_and_normalizes_valid_email():
    with _client() as client:
        response = client.post(
            "/auth/register",
            json={
                "email": "  Alice.Smith+alerts@Example.COM  ",
                "password": "correct horse battery",
            },
        )
        assert response.status_code == 200
        assert response.json()["email"] == "alice.smith+alerts@example.com"


@pytest.mark.parametrize(
    "email",
    [
        "",
        "not-an-email",
        "user@",
        "@example.com",
        "user@@example.com",
        "user@example",
        "user@example.c",
        "user@.example.com",
        "user@example..com",
        "user@example-.com",
        "user@-example.com",
        "user name@example.com",
        ".user@example.com",
        "user.@example.com",
        "user..name@example.com",
        "user@example.com\nBcc:evil@example.com",
        "user@exa mple.com",
    ],
)
def test_register_rejects_malformed_email_with_400(email):
    with _client() as client:
        response = client.post(
            "/auth/register",
            json={"email": email, "password": "password123"},
        )
        assert response.status_code == 400
        detail = response.json()["detail"]
        assert detail["code"] == "invalid_email"
        assert "valid email" in detail["message"].lower()


@pytest.mark.parametrize(
    "email",
    [
        "user@mailinator.com",
        "user@tempmail.com",
        "user@temp-mail.org",
        "user@guerrillamail.com",
        "user@10minutemail.com",
        "user@yopmail.com",
        "user@throwawaymail.com",
        "user@trashmail.com",
        "user@getnada.com",
        "user@sharklasers.com",
        "user@dispostable.com",
        "user@fakeinbox.com",
        "user@maildrop.cc",
        "user@mintemail.com",
        "user@mohmal.com",
        "user@emailondeck.com",
        "user@burnermail.io",
        "user@tempail.com",
        "user@harakirimail.com",
        "user@sub.mailinator.com",
        "user@deep.sub.yopmail.com",
        "user@MAILINATOR.COM",
    ],
)
def test_register_rejects_disposable_and_subdomain_emails_with_400(email):
    with _client() as client:
        response = client.post(
            "/auth/register",
            json={"email": email, "password": "password123"},
        )
        assert response.status_code == 400
        detail = response.json()["detail"]
        assert detail["code"] == "disposable_email"
        assert "temporary" in detail["message"].lower() or "disposable" in detail["message"].lower()


def test_login_logout_and_cookie_auth_binds_user_data():
    with _client() as client:
        registered = client.post(
            "/auth/register",
            json={"email": "alice@example.com", "password": "correct horse battery"},
        )
        assert registered.status_code == 200
        alice_id = registered.json()["user_id"]

        synced = client.post(
            "/sync/transactions",
            json={"user_id": "victim", "transactions": [_txn()]},
        )
        assert synced.status_code == 200
        assert synced.json()["user_id"] == alice_id
        assert synced.json()["transactions"][0]["user_id"] == alice_id

        # Spoofed user_id is ignored while authenticated by cookie.
        listed = client.get("/transactions", params={"user_id": "victim"})
        assert listed.status_code == 200
        assert listed.json()["user_id"] == alice_id
        assert listed.json()["count"] == 1
        assert listed.json()["transactions"][0]["description"] == "UPI/AMAZON PAY SECRET"

        logged_out = client.post("/auth/logout")
        assert logged_out.status_code == 200
        assert client.get("/auth/me").status_code == 401

        bad_login = client.post(
            "/auth/login",
            json={"email": "alice@example.com", "password": "wrong password"},
        )
        assert bad_login.status_code == 401
        assert bad_login.json()["detail"]["code"] == "invalid_credentials"

        login = client.post(
            "/auth/login",
            json={"email": "ALICE@example.com", "password": "correct horse battery"},
        )
        assert login.status_code == 200
        assert "httponly" in login.headers["set-cookie"].lower()
        assert "secure" in login.headers["set-cookie"].lower()
        me = client.get("/auth/me")
        assert me.status_code == 200
        assert me.json()["user_id"] == alice_id


def test_session_cookie_works_in_firebase_mode_alongside_bearer_tokens():
    settings = make_settings(auth_mode="firebase", session_cookie_secure=True)
    app = create_app(
        settings,
        store=InMemoryStore(),
        token_verifier=lambda token: "uid-android" if token == "android-token" else None,
    )
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("/auth/me").status_code == 401
        assert client.post(
            "/auth/register",
            json={"email": "user@example.com", "password": "password123"},
        ).status_code == 200
        me = client.get("/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "user@example.com"

        client.cookies.clear()
        assert client.get(
            "/transactions", headers={"Authorization": "Bearer android-token"}
        ).status_code == 200
        assert client.get(
            "/transactions", headers={"Authorization": "Bearer bad-token"}
        ).status_code == 401


def test_aes_gcm_roundtrip_and_tamper_detection():
    encryptor = FieldEncryptor(os.urandom(32))
    plaintext = "UPI/AMAZON PAY SECRET"
    ciphertext = encryptor.encrypt_value(plaintext, "alice", "description")

    assert ciphertext.startswith(CIPHERTEXT_PREFIX)
    assert plaintext not in ciphertext
    assert encryptor.decrypt_value(ciphertext, "alice", "description") == plaintext
    assert encryptor.decrypt_value(plaintext, "alice", "description") == plaintext
    # Random nonce means repeated encryptions differ.
    assert ciphertext != encryptor.encrypt_value(plaintext, "alice", "description")

    raw = bytearray(
        base64.urlsafe_b64decode(ciphertext[len(CIPHERTEXT_PREFIX) :])
    )
    raw[-1] ^= 0x01
    tampered = CIPHERTEXT_PREFIX + base64.urlsafe_b64encode(bytes(raw)).decode()
    with pytest.raises(EncryptionError):
        encryptor.decrypt_value(tampered, "alice", "description")


def test_encryption_cross_user_key_isolation_and_field_binding():
    encryptor = FieldEncryptor(os.urandom(32))
    ciphertext = encryptor.encrypt_value("merchant secret", "alice", "merchant")

    assert encryptor.decrypt_value(ciphertext, "alice", "merchant") == "merchant secret"
    with pytest.raises(EncryptionError):
        encryptor.decrypt_value(ciphertext, "bob", "merchant")
    with pytest.raises(EncryptionError):
        encryptor.decrypt_value(ciphertext, "alice", "description")

    assert encryptor.user_key("alice") != encryptor.user_key("bob")


def test_encryption_master_key_env_and_ephemeral_fallback(monkeypatch):
    monkeypatch.setenv("ENCRYPTION_MASTER_KEY", "a" * 64)
    first = FieldEncryptor()
    second = FieldEncryptor("a" * 64)
    token = first.encrypt_value("secret", "alice", "description")
    assert second.decrypt_value(token, "alice", "description") == "secret"
    assert encrypt_field("x", "alice", "merchant") != "x"
    assert decrypt_field(encrypt_field("x", "alice", "merchant"), "alice", "merchant") == "x"

    monkeypatch.delenv("ENCRYPTION_MASTER_KEY", raising=False)
    fallback = FieldEncryptor()
    fallback_token = fallback.encrypt_value("local secret", "dev", "reference")
    assert fallback.decrypt_value(fallback_token, "dev", "reference") == "local secret"


def test_inmemory_store_encrypts_sensitive_fields_at_rest_and_decrypts_on_read():
    encryptor = FieldEncryptor(os.urandom(32))
    store = InMemoryStore(encryptor=encryptor)
    created, was_created = store.add_internal_transaction_with_status(
        "alice", {**_txn(), "id": "txn-1"}
    )
    assert was_created is True
    assert created["description"] == "UPI/AMAZON PAY SECRET"
    assert created["merchant"] == "Amazon Secret Merchant"
    assert created["reference"] == "UTR-SECRET-123456789"

    stored = store._users["alice"].transactions["txn-1"]
    for field in ("description", "merchant", "reference"):
        assert stored[field].startswith(CIPHERTEXT_PREFIX)
        assert "SECRET" not in stored[field]

    read_back = store.get_transaction("alice", "txn-1")
    assert read_back["description"] == "UPI/AMAZON PAY SECRET"
    assert read_back["merchant"] == "Amazon Secret Merchant"
    assert read_back["reference"] == "UTR-SECRET-123456789"

    listed = store.get_transactions("alice")
    assert listed[0]["merchant"] == "Amazon Secret Merchant"


def test_firestore_store_encrypts_sensitive_fields_at_rest_and_decrypts_on_read():
    fake = FakeFirestoreClient()
    store = FirestoreStore(client=fake, encryptor=FieldEncryptor(os.urandom(32)))
    created, was_created = store.add_internal_transaction_with_status(
        "alice", {**_txn(), "id": "txn-1"}
    )
    assert was_created is True
    assert created["description"] == "UPI/AMAZON PAY SECRET"

    stored = fake.root["users"]["alice"]["collections"]["transactions"]["txn-1"]["data"]
    for field in ("description", "merchant", "reference"):
        assert stored[field].startswith(CIPHERTEXT_PREFIX)
        assert "SECRET" not in stored[field]

    read_back = store.get_transaction("alice", "txn-1")
    assert read_back["description"] == "UPI/AMAZON PAY SECRET"
    assert read_back["merchant"] == "Amazon Secret Merchant"
    assert read_back["reference"] == "UTR-SECRET-123456789"

    listed = store.get_transactions("alice")
    assert listed[0]["reference"] == "UTR-SECRET-123456789"


def test_auth_service_rejects_expired_or_tampered_tokens():
    service = AuthService(make_settings(session_secret="unit-test-secret", session_ttl_seconds=-1))
    user = service.register("alice@example.com", "password123")
    token = service.create_session_token(user)
    with pytest.raises(AuthenticationError):
        service.verify_session_token(token)
    other = AuthService(make_settings(session_secret="different-secret"))
    valid_other = other.register("bob@example.com", "password123")
    with pytest.raises(AuthenticationError):
        service.verify_session_token(other.create_session_token(valid_other))
