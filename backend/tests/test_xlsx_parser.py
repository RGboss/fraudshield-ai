from __future__ import annotations

from datetime import date

import pytest

from app.parsing.models import (
    StatementParseError,
    XLSXPasswordRequiredError,
    XLSXWrongPasswordError,
)
from app.parsing.xlsx_parser import parse_xlsx_statement
from tests.helpers import make_xlsx_bytes


def test_parse_xlsx_statement_with_preamble_dates_currency_and_redaction():
    rows = [
        ["FraudShield Bank"],
        ["Account Number: 123456789012"],
        ["Statement Period: 01/04/2025 to 30/04/2025"],
        [],
        ["Txn Date", "Value Date", "Narration", "Withdrawal Amt.", "Deposit Amt.", "Balance", "UTR/RRN"],
        [date(2025, 4, 1), date(2025, 4, 1), "UPI/111/AMAZON PAY/YESB", "₹1,250.00", None, "10,000.00", "UTR123456789"],
        ["02-Apr-2025", "02-Apr-2025", "NEFT/ACME CORP/SALARY OTP 654321", None, "2.5 lakhs", "2,60,000.00", "RRN998877665"],
    ]
    parsed = parse_xlsx_statement(make_xlsx_bytes(rows))
    assert parsed.file_type == "xlsx"
    assert len(parsed.transactions) == 2
    assert parsed.redaction_counts.get("account") >= 1
    assert parsed.redaction_counts.get("otp") >= 1
    first, second = parsed.transactions
    assert first.date == "2025-04-01"
    assert first.amount_paise == -125000
    assert first.balance_paise == 1000000
    assert second.date == "2025-04-02"
    assert second.amount_paise == 25000000
    combined = str(first.raw_source) + str(second.raw_source) + str(second.description)
    assert "123456789012" not in combined
    assert "654321" not in combined


@pytest.mark.parametrize("payload", [b"", b"not an xlsx file"])
def test_xlsx_parser_rejects_empty_or_invalid_payloads(payload: bytes):
    with pytest.raises(StatementParseError):
        parse_xlsx_statement(payload)


def test_parse_password_protected_xlsx_in_memory_and_rejects_bad_password():
    rows = [
        ["Txn Date", "Value Date", "Narration", "Withdrawal Amt.", "Deposit Amt.", "Balance", "UTR/RRN"],
        ["01/04/2025", "01/04/2025", "UPI/111/AMAZON PAY/YESB", "1,250.00", None, "10,000.00", "UTR123456789"],
    ]
    password = "TopSecret-XLSX-Pass-42"
    encrypted = make_xlsx_bytes(rows, password=password)

    with pytest.raises(XLSXPasswordRequiredError):
        parse_xlsx_statement(encrypted)
    with pytest.raises(XLSXWrongPasswordError):
        parse_xlsx_statement(encrypted, password="wrong-pass")

    parsed = parse_xlsx_statement(encrypted, password=password)
    assert parsed.file_type == "xlsx"
    assert len(parsed.transactions) == 1
    assert parsed.transactions[0].amount_paise == -125000
    assert password not in str(parsed.metadata)
