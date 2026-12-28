from __future__ import annotations

from fastapi.testclient import TestClient


def _txn(key: str, **overrides):
    payload = {
        "idempotency_key": key,
        "date": "2025-04-01",
        "description": "UPI/AMAZON PAY",
        "merchant": "Amazon",
        "reference": "UTR123456789",
        "amount_paise": -125000,
        "direction": "debit",
    }
    payload.update(overrides)
    return payload


def test_sync_batch_is_idempotent_and_user_scoped(client: TestClient):
    batch = {
        "user_id": "alice",
        "transactions": [
            _txn("idem-1"),
            _txn("idem-2", description="Salary", merchant="ACME", amount_paise=5000000, direction="credit"),
        ],
    }
    first = client.post("/sync/transactions", json=batch)
    assert first.status_code == 200
    body = first.json()
    assert body["user_id"] == "alice"
    assert body["received"] == 2
    assert body["inserted"] == 2
    assert body["duplicates"] == 0
    assert len(body["transactions"]) == 2
    assert all(item["source"] == "ledger" for item in body["transactions"])

    second = client.post("/sync/transactions", json=batch)
    assert second.status_code == 200
    assert second.json()["inserted"] == 0
    assert second.json()["duplicates"] == 2

    partial_retry = client.post(
        "/sync/transactions",
        json={
            "user_id": "alice",
            "transactions": [_txn("idem-1"), _txn("idem-3")],
        },
    )
    assert partial_retry.status_code == 200
    assert partial_retry.json()["inserted"] == 1
    assert partial_retry.json()["duplicates"] == 1

    alice_txns = client.get("/transactions", params={"user_id": "alice"}).json()["transactions"]
    assert len(alice_txns) == 3

    # Same idempotency keys in a different user scope are stored independently.
    bob = client.post("/sync/transactions", json={**batch, "user_id": "bob"})
    assert bob.status_code == 200
    assert bob.json()["inserted"] == 2
    bob_txns = client.get("/transactions", params={"user_id": "bob"}).json()["transactions"]
    assert len(bob_txns) == 2
    assert all(txn["user_id"] == "bob" for txn in bob_txns)


def test_sync_rejects_unredacted_otp_pin_cvv_without_partial_writes(client: TestClient):
    cases = [
        ("description", "Your OTP is 654321", "otp"),
        ("description", "UPI PIN: 4321", "pin"),
        ("merchant", "Merchant CVV 987", "cvv"),
        ("reference", "card security code: 3210", "cvv"),
        ("otp", "654321", "otp"),
        ("pin", 4321, "pin"),
        ("cvv", "987", "cvv"),
    ]
    for index, (field, value, kind) in enumerate(cases):
        response = client.post(
            "/sync/transactions",
            json={
                "user_id": "carol",
                "transactions": [
                    _txn(f"ok-{index}"),
                    _txn(f"leak-{index}", **{field: value}),
                ],
            },
        )
        assert response.status_code == 422
        detail = response.json()["detail"]
        assert detail["code"] == "sensitive_data_detected"
        assert detail["transaction_index"] == 1
        assert kind in detail["kinds"]
        assert detail["field"] == field

    assert client.get("/transactions", params={"user_id": "carol"}).json()["count"] == 0


def test_sync_requires_user_id_and_valid_transactions(client: TestClient):
    missing = client.post(
        "/sync/transactions",
        json={"transactions": [_txn("idem-1")]},
    )
    assert missing.status_code == 422
    assert missing.json()["detail"]["code"] == "invalid_user_id"

    blank = client.post(
        "/sync/transactions",
        json={"user_id": "   ", "transactions": [_txn("idem-1")]},
    )
    assert blank.status_code == 422
    assert blank.json()["detail"]["code"] == "invalid_user_id"

    bad_list = client.post(
        "/sync/transactions",
        json={"user_id": "alice", "transactions": "nope"},
    )
    assert bad_list.status_code == 422
    assert bad_list.json()["detail"]["code"] == "invalid_transactions"

    bad_txn = client.post(
        "/sync/transactions",
        json={"user_id": "alice", "transactions": [{"idempotency_key": "x", "amount_paise": 100}]},
    )
    assert bad_txn.status_code == 422
    assert bad_txn.json()["detail"]["code"] == "invalid_transaction"
    assert client.get("/transactions", params={"user_id": "alice"}).json()["count"] == 0


def test_delete_user_data_is_strictly_user_specific_for_synced_data(client: TestClient):
    for user in ("dave", "erin", "default"):
        response = client.post(
            "/sync/transactions",
            json={"user_id": user, "transactions": [_txn(f"idem-{user}")]},
        )
        assert response.status_code == 200
        assert response.json()["inserted"] == 1

    deleted = client.delete("/user/data", params={"user_id": "dave"})
    assert deleted.status_code == 200
    body = deleted.json()
    assert body["user_id"] == "dave"
    assert body["transactions_deleted"] == 1
    assert body["uploads_deleted"] == 0

    assert client.get("/transactions", params={"user_id": "dave"}).json()["count"] == 0
    assert client.get("/transactions", params={"user_id": "erin"}).json()["count"] == 1
    assert client.get("/transactions", params={"user_id": "default"}).json()["count"] == 1
    assert client.get("/transactions").json()["count"] == 1
