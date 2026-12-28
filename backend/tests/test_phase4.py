from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app import ai as ai_module


def _sync(client: TestClient, user_id: str, transactions: list[dict]) -> dict:
    response = client.post(
        "/sync/transactions", json={"user_id": user_id, "transactions": transactions}
    )
    assert response.status_code == 200
    return response.json()


def _txn(key: str, **overrides) -> dict:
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


class _FakeGeminiResponse:
    def __init__(self, text: str) -> None:
        self._text = text

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {
            "candidates": [
                {"content": {"parts": [{"text": self._text}]}}
            ]
        }


def test_explain_uses_mocked_gemini_and_keeps_deterministic_status(
    client: TestClient, monkeypatch
):
    _sync(
        client,
        "alice",
        [
            _txn(
                "large-1",
                amount_paise=-6000001,
                description="Large purchase",
                merchant="Luxury Store",
            )
        ],
    )
    captured: dict = {}

    def fake_post(url, *, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["payload"] = json
        return _FakeGeminiResponse(
            "AI says this is normal and tries to claim status NONE."
        )

    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(ai_module.httpx, "post", fake_post)

    response = client.post(
        "/transactions/large-1/explain", params={"user_id": "alice"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "gemini"
    assert body["used_gemini"] is True
    assert body["fallback"] is False
    assert "AI says this is normal" in body["explanation"]
    assert "LARGE_AMOUNT" in body["anomaly_flags"]
    assert "LARGE_AMOUNT" in body["anomaly_status"]
    assert body["anomaly_status"] != "NONE"
    assert "key=test-gemini-key" in captured["url"]
    assert "generateContent" in captured["url"]


def test_explain_falls_back_to_deterministic_template_without_gemini(
    client: TestClient, monkeypatch
):
    _sync(
        client,
        "bob",
        [
            _txn(
                "round-1",
                amount_paise=-300000,
                description="Rent payment",
                merchant="Landlord",
            )
        ],
    )
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def fail_if_called(*args, **kwargs):
        raise AssertionError("Gemini must not be called without an API key")

    monkeypatch.setattr(ai_module.httpx, "post", fail_if_called)

    response = client.post(
        "/transactions/round-1/explain", params={"user_id": "bob"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "template"
    assert body["explanation_source"] == "deterministic_template"
    assert body["fallback"] is True
    assert body["used_gemini"] is False
    assert "ROUND_AMOUNT" in body["anomaly_status"]
    assert "ROUND_AMOUNT" in body["explanation"]


def test_privacy_redaction_before_ai_payload(client: TestClient, monkeypatch):
    _sync(
        client,
        "carol",
        [
            _txn(
                "private-1",
                amount_paise=-300000,
                description=(
                    "Payment to card 4111 1111 1111 1111 from Account Number: "
                    "123456789012"
                ),
                merchant="Private Merchant",
                reference="SECRET-REFERENCE-999",
            )
        ],
    )
    captured: dict = {}

    def fake_post(url, *, headers=None, json=None, timeout=None):
        captured["payload"] = json
        return _FakeGeminiResponse("Explanation using sanitized data only.")

    monkeypatch.setenv("GEMINI_API_KEY", "secret-test-key")
    monkeypatch.setattr(ai_module.httpx, "post", fake_post)

    response = client.post(
        "/transactions/private-1/explain", params={"user_id": "carol"}
    )
    assert response.status_code == 200
    serialized = json.dumps(captured["payload"])
    for secret in (
        "4111 1111 1111 1111",
        "123456789012",
        "SECRET-REFERENCE-999",
        "secret-test-key",
    ):
        assert secret not in serialized
    assert "carol" not in serialized
    assert "REDACTED" in serialized
    assert "anomaly_status" in serialized
    assert "Private Merchant" in serialized


def test_analytics_summary_excludes_failed_and_is_user_scoped(client: TestClient):
    _sync(
        client,
        "dave",
        [
            _txn(
                "food-1",
                amount_paise=-125000,
                description="UPI/SWIGGY/YESB",
                merchant="Swiggy",
                category="Food",
                transaction_status="SUCCESS",
            ),
            _txn(
                "shop-1",
                amount_paise=-500050,
                description="UPI/AMAZON/YESB",
                merchant="Amazon",
                category="Shopping",
                transaction_status="SUCCESS",
            ),
            _txn(
                "large-1",
                amount_paise=-6000050,
                description="UPI/FLIPKART/YESB",
                merchant="Flipkart",
                category="Shopping",
                transaction_status="SUCCESS",
            ),
            _txn(
                "failed-1",
                amount_paise=-700000,
                description="UPI/FLIPKART/YESB",
                merchant="Flipkart",
                category="Shopping",
                transaction_status="FAILED",
            ),
            _txn(
                "salary-1",
                amount_paise=2000050,
                description="NEFT/ACME CORP/SALARY",
                merchant="ACME CORP",
                category="Income",
                direction="credit",
                transaction_status="SUCCESS",
            ),
        ],
    )
    _sync(
        client,
        "erin",
        [
            _txn(
                "other-user-1",
                amount_paise=-990000,
                merchant="Swiggy",
                category="Food",
            )
        ],
    )

    response = client.get("/analytics/summary", params={"user_id": "dave"})
    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == "dave"
    assert body["total_spending_paise"] == 6625100
    assert body["failed_transaction_count"] == 1
    assert body["included_transaction_count"] == 4
    assert body["category_breakdown"]["Food"] == 125000
    assert body["category_breakdown"]["Shopping"] == 6500100
    assert body["category_breakdown_details"]["Shopping"]["count"] == 2
    assert body["anomaly_trend_counts"]["LARGE_AMOUNT"] == 1
    assert "ROUND_AMOUNT" not in body["anomaly_trend_counts"]
    assert body["top_merchants"][0]["merchant"] == "Flipkart"
    assert body["top_merchants"][0]["total_paise"] == 6000050
    assert body["top_merchants"][1]["merchant"] == "Amazon"
    assert all(item["merchant"] != "ACME CORP" for item in body["top_merchants"])

    erin = client.get("/analytics/summary", params={"user_id": "erin"}).json()
    assert erin["total_spending_paise"] == 990000
    assert erin["category_breakdown"] == {"Food": 990000}
