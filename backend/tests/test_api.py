from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.main import create_app
from app.store import InMemoryStore

from tests.conftest import make_settings
from tests.helpers import (
    STANDARD_CSV_HEADER,
    STANDARD_CSV_ROWS,
    STANDARD_PDF_LINES,
    make_csv_bytes,
    make_pdf_bytes,
    make_xlsx_bytes,
)


def test_health_endpoint(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "fraudshield-ai-backend"


def test_upload_csv_redacts_secrets_and_lists_transactions(client: TestClient):
    header = ["Date", "Narration", "Withdrawal", "Deposit", "Balance", "UTR"]
    rows = [
        [
            "01/04/2025",
            "Card 4111 1111 1111 1111 OTP 654321 UPI PIN 4321 CVV 987",
            "1,250.00",
            "",
            "10,000.00",
            "UTR123456789",
        ],
        ["02-Apr-2025", "NEFT/ACME CORP/SALARY", "", "2,60,000.00", "2,60,000.00", "RRN998877665"],
    ]
    data = make_csv_bytes(rows, header)
    response = client.post(
        "/statements/upload",
        files={"file": ("statement.csv", data, "text/csv")},
        data={"user_id": "alice"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == "alice"
    assert body["file_type"] == "csv"
    assert body["transaction_count"] == 2
    serialized = json.dumps(body)
    for secret in ("4111 1111 1111 1111", "654321", "4321", "987"):
        assert secret not in serialized
    assert body["redaction_summary"]["counts"]["otp"] >= 1
    assert body["redaction_summary"]["counts"]["card"] >= 1

    listing = client.get("/transactions", params={"user_id": "alice"})
    assert listing.status_code == 200
    items = listing.json()["transactions"]
    assert len(items) == 2
    assert all(txn["source"] == "statement" for txn in items)
    assert "4111 1111 1111 1111" not in json.dumps(items)

    statements_only = client.get(
        "/transactions", params={"user_id": "alice", "source": "statement"}
    ).json()
    assert statements_only["count"] == 2



def test_upload_xlsx_statement_with_preamble_and_redaction(client: TestClient):
    rows = [
        ["FraudShield Bank"],
        ["Account Number: 999888777666"],
        [],
        STANDARD_CSV_HEADER,
        [
            "01/04/2025",
            "01/04/2025",
            "UPI/123456789012/AMAZON PAY/YESB OTP 654321",
            "1,250.00",
            "",
            "10,000.00",
            "UTR123456789",
        ],
        ["02-Apr-2025", "02-Apr-2025", "NEFT/ACME CORP/SALARY", "", "2.5 lakhs", "2,60,000.00", "RRN998877665"],
        ["03/04/2025", "03/04/2025", "UPI/999/AMAZON PAY REFUND", "500.00", "", "2,59,500.00", "UTR000111222"],
    ]
    response = client.post(
        "/statements/upload",
        files={
            "file": (
                "statement.xlsx",
                make_xlsx_bytes(rows),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"user_id": "alice"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["file_type"] == "xlsx"
    assert body["transaction_count"] == 3
    assert body["transactions"][0]["amount_paise"] == -125000
    assert body["transactions"][1]["amount_paise"] == 25000000
    assert body["redaction_summary"]["counts"]["account"] >= 1
    assert body["redaction_summary"]["counts"]["otp"] >= 1
    serialized = json.dumps(body)
    assert "999888777666" not in serialized
    assert "654321" not in serialized

def test_upload_password_protected_xlsx_and_never_logs_password(
    client: TestClient, caplog
):
    password = "TopSecret-XLSX-Pass-42"
    rows = [
        STANDARD_CSV_HEADER,
        [
            "01/04/2025",
            "01/04/2025",
            "UPI/123456789012/AMAZON PAY/YESB",
            "1,250.00",
            "",
            "10,000.00",
            "UTR123456789",
        ],
    ]
    data = make_xlsx_bytes(rows, password=password)
    caplog.set_level("DEBUG")

    missing = client.post(
        "/statements/upload",
        files={"file": ("statement.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"user_id": "bob"},
    )
    assert missing.status_code == 400
    assert missing.json()["detail"]["code"] == "xlsx_password_required"

    wrong = client.post(
        "/statements/upload",
        files={"file": ("statement.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"user_id": "bob", "password": "wrong-pass"},
    )
    assert wrong.status_code == 400
    assert wrong.json()["detail"]["code"] == "xlsx_wrong_password"

    ok = client.post(
        "/statements/upload",
        files={"file": ("statement.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"user_id": "bob", "password": password},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["file_type"] == "xlsx"
    assert body["transaction_count"] == 1
    assert body["transactions"][0]["amount_paise"] == -125000
    assert password not in json.dumps(body)
    assert password not in caplog.text
    assert "wrong-pass" not in caplog.text


def test_upload_password_protected_pdf_and_never_logs_password(client: TestClient, caplog):
    password = "TopSecret-PDF-Pass-42"
    data = make_pdf_bytes(STANDARD_PDF_LINES, password=password)
    caplog.set_level("DEBUG")

    missing = client.post(
        "/statements/upload",
        files={"file": ("statement.pdf", data, "application/pdf")},
        data={"user_id": "bob"},
    )
    assert missing.status_code == 400
    assert missing.json()["detail"]["code"] == "pdf_password_required"

    wrong = client.post(
        "/statements/upload",
        files={"file": ("statement.pdf", data, "application/pdf")},
        data={"user_id": "bob", "password": "wrong-pass"},
    )
    assert wrong.status_code == 400
    assert wrong.json()["detail"]["code"] == "pdf_wrong_password"

    ok = client.post(
        "/statements/upload",
        files={"file": ("statement.pdf", data, "application/pdf")},
        data={"user_id": "bob", "password": password},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["file_type"] == "pdf"
    assert body["page_count"] == 1
    assert body["transaction_count"] == 3
    assert password not in json.dumps(body)
    assert password not in caplog.text
    assert "wrong-pass" not in caplog.text
    for txn in body["transactions"]:
        assert txn["reference"] in {"UTR123456789", "RRN998877665", "UTR000111222"}


def test_upload_size_page_limit_and_file_type_errors(tmp_path):
    store = InMemoryStore()
    small = make_settings(max_upload_bytes=128, max_pdf_pages=1)
    app = create_app(app_settings=small, store=store)
    with TestClient(app) as client:
        too_big = client.post(
            "/statements/upload",
            files={"file": ("big.csv", b"x" * 200, "text/csv")},
        )
        assert too_big.status_code == 413
        assert too_big.json()["detail"]["code"] == "file_too_large"

        unsupported = client.post(
            "/statements/upload",
            files={"file": ("malware.exe", b"whatever", "application/octet-stream")},
        )
        assert unsupported.status_code == 415

        bad_csv = client.post(
            "/statements/upload",
            files={"file": ("bad.csv", b"random,text\n1,2\n", "text/csv")},
        )
        assert bad_csv.status_code == 422
        assert bad_csv.json()["detail"]["code"] == "statement_parse_error"

    page_store = InMemoryStore()
    page_app = create_app(
        app_settings=make_settings(max_pdf_pages=1), store=page_store
    )
    with TestClient(page_app) as client:
        two_pages = make_pdf_bytes(STANDARD_PDF_LINES, pages=2)
        response = client.post(
            "/statements/upload",
            files={"file": ("two.pdf", two_pages, "application/pdf")},
        )
        assert response.status_code == 400
        assert response.json()["detail"]["code"] == "pdf_page_limit_exceeded"


def test_reconcile_confirm_and_reject_flow(client: TestClient):
    statement_rows = [
        ["01/04/2025", "01/04/2025", "UPI/111/AMAZON PAY/YESB", "1,250.00", "", "8,750.00", "UTR123456789"],
        ["02/04/2025", "02/04/2025", "NEFT/ACME CORP/SALARY", "", "50,000.00", "58,750.00", "RRN998877665"],
        ["03/04/2025", "03/04/2025", "UPI/222/SWIGGY/YESB", "500.00", "", "58,250.00", ""],
    ]
    upload = client.post(
        "/statements/upload",
        files={
            "file": (
                "statement.csv",
                make_csv_bytes(statement_rows, STANDARD_CSV_HEADER),
                "text/csv",
            )
        },
        data={"user_id": "carol"},
    )
    assert upload.status_code == 200

    reconcile = client.post(
        "/reconcile",
        json={
            "user_id": "carol",
            "internal_transactions": [
                {
                    "id": "led_exact",
                    "date": "01/04/2025",
                    "description": "Amazon order",
                    "merchant": "Amazon",
                    "reference": "utr123456789",
                    "amount": "1250.00",
                    "direction": "debit",
                },
                {
                    "id": "led_fuzzy",
                    "date": "2025-04-03",
                    "description": "Salary credit",
                    "merchant": "ACME CORP",
                    "amount": "50000.00",
                    "direction": "credit",
                },
                {
                    "id": "led_swiggy_1",
                    "date": "2025-04-01",
                    "description": "Swiggy order",
                    "merchant": "SWIGGY",
                    "amount_paise": -50000,
                    "direction": "debit",
                },
                {
                    "id": "led_swiggy_2",
                    "date": "2025-04-02",
                    "description": "Swiggy order 2",
                    "merchant": "SWIGGY",
                    "amount_paise": -50000,
                    "direction": "debit",
                },
            ],
        },
    )
    assert reconcile.status_code == 200
    report = reconcile.json()
    summary = report["summary"]
    assert summary["exact_matches"] == 1
    assert summary["fuzzy_matches"] == 1
    assert summary["ambiguous"] == 1
    assert len(report["ambiguous"][0]["candidates"]) == 2

    ambiguous = report["ambiguous"][0]
    statement_id = ambiguous["statement_transaction_id"]

    # Reject one candidate; the remaining single candidate is then unambiguous.
    rejected = client.post(
        "/reconcile/confirm",
        json={
            "user_id": "carol",
            "statement_transaction_id": statement_id,
            "ledger_transaction_id": "led_swiggy_2",
            "decision": "reject",
        },
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["report"]["summary"]["ambiguous"] == 0
    assert rejected.json()["report"]["summary"]["fuzzy_matches"] == 2

    confirmed = client.post(
        "/reconcile/confirm",
        json={
            "user_id": "carol",
            "bank_transaction_id": statement_id,
            "internal_transaction_id": "led_swiggy_1",
            "decision": "confirm",
        },
    )
    assert confirmed.status_code == 200
    body = confirmed.json()
    assert body["status"] == "confirmed"
    assert body["match"]["tier"] == "manual"
    assert body["statement_transaction_id"] == statement_id
    assert body["ledger_transaction_id"] == "led_swiggy_1"
    assert body["report"]["summary"]["manual_matches"] == 1
    assert body["report"]["summary"]["ambiguous"] == 0
    assert body["report"]["summary"]["fuzzy_matches"] == 1

    txns = client.get("/transactions", params={"user_id": "carol"}).json()["transactions"]
    by_id = {t["id"]: t for t in txns}
    assert by_id[statement_id]["status"] == "matched_manual"
    assert by_id["led_swiggy_1"]["status"] == "matched_manual"
    assert by_id["led_exact"]["status"] == "matched_exact"
    assert by_id["led_fuzzy"]["status"] == "matched_fuzzy"
    # All source records preserved (3 statement + 4 ledger).
    assert len(txns) == 7

    filtered = client.get(
        "/transactions",
        params={"user_id": "carol", "status": "matched_manual"},
    ).json()
    assert filtered["count"] == 2


def test_confirm_validation_errors(client: TestClient):
    response = client.post(
        "/reconcile/confirm",
        json={
            "user_id": "nobody",
            "statement_transaction_id": "missing",
            "ledger_transaction_id": "missing2",
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "transaction_not_found"


def test_delete_user_data_removes_only_requested_user(client: TestClient):
    data = make_csv_bytes(STANDARD_CSV_ROWS, STANDARD_CSV_HEADER)
    for user in ("dave", "erin"):
        response = client.post(
            "/statements/upload",
            files={"file": ("statement.csv", data, "text/csv")},
            data={"user_id": user},
        )
        assert response.status_code == 200
    assert client.get("/transactions", params={"user_id": "dave"}).json()["count"] == 3
    assert client.get("/transactions", params={"user_id": "erin"}).json()["count"] == 3

    deleted = client.delete("/user/data", params={"user_id": "dave"})
    assert deleted.status_code == 200
    body = deleted.json()
    assert body["status"] == "deleted"
    assert body["transactions_deleted"] == 3
    assert body["uploads_deleted"] == 1
    assert client.get("/transactions", params={"user_id": "dave"}).json()["count"] == 0
    assert client.get("/transactions", params={"user_id": "erin"}).json()["count"] == 3

    again = client.delete("/user/data", params={"user_id": "dave"})
    assert again.json()["transactions_deleted"] == 0
