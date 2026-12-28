from __future__ import annotations

import pytest

from app.parsing.csv_parser import parse_csv_statement
from app.parsing.models import StatementParseError

from tests.helpers import STANDARD_CSV_HEADER, STANDARD_CSV_ROWS, make_csv_bytes


def test_parse_standard_bank_statement_csv_with_preamble():
    body = make_csv_bytes(STANDARD_CSV_ROWS, STANDARD_CSV_HEADER)
    data = (
        b"FraudShield Bank\nAccount Number: 123456789012\n\n" + body
    )
    parsed = parse_csv_statement(data)
    assert parsed.file_type == "csv"
    assert len(parsed.transactions) == 3
    assert parsed.redaction_counts.get("account") == 1

    first, second, third = parsed.transactions
    assert first.date == "2025-04-01"
    assert first.value_date == "2025-04-01"
    assert first.amount_paise == -125000
    assert first.balance_paise == 1000000
    assert first.reference == "UTR123456789"
    assert first.merchant == "AMAZON"

    assert second.date == "2025-04-02"
    assert second.amount_paise == 25000000
    assert second.balance_paise == 26000000
    assert second.reference == "RRN998877665"
    assert second.merchant == "ACME CORP"

    assert third.amount_paise == -50000
    assert third.reference == "UTR000111222"


def test_parse_csv_with_only_amount_column_and_dd_mmm_date():
    header = ["Date", "Narration", "Amount (INR)", "Balance", "Ref No"]
    rows = [
        ["01-Apr-2025", "UPI/111/SWIGGY/YESB", "500.00 Dr", "10,000.00 Cr", "UTR111222333"],
        ["02-Apr-2025", "IMPS/222/ACME CORP", "2,000.00 Cr", "12,000.00 Cr", "RRN444555666"],
    ]
    parsed = parse_csv_statement(make_csv_bytes(rows, header))
    assert [t.amount_paise for t in parsed.transactions] == [-50000, 200000]
    assert parsed.transactions[0].date == "2025-04-01"
    assert parsed.transactions[0].reference == "UTR111222333"


def test_csv_parser_redacts_secrets_in_fields_and_raw_source():
    header = ["Date", "Narration", "Withdrawal", "Balance", "UTR"]
    rows = [
        [
            "01/04/2025",
            "Card 4111 1111 1111 1111 OTP 654321 CVV 987 ATM PIN 4321 for Account Number: 999888777666",
            "1,000.00",
            "5,000.00",
            "UTR123456789",
        ]
    ]
    parsed = parse_csv_statement(make_csv_bytes(rows, header))
    txn = parsed.transactions[0]
    combined = str(txn.description) + str(txn.merchant) + str(txn.raw_source)
    for secret in ("4111 1111 1111 1111", "654321", "987", "4321", "999888777666"):
        assert secret not in combined
    assert parsed.redaction_counts["card"] >= 1
    assert parsed.redaction_counts["otp"] >= 1
    assert parsed.redaction_counts["account"] >= 1
    assert txn.reference == "UTR123456789"


def test_csv_parser_handles_unquoted_indian_comma_amounts_and_balance_inference():
    body = (
        b"Date,Narration,Withdrawal,Deposit,Balance,UTR\n"
        b"01/04/2025,UPI/1/AMAZON PAY,1,250.00,,10,000.00,UTR111222333\n"
        b"02/04/2025,UPI/2/ACME CORP,,2,500.00,12,500.00,UTR444555666\n"
    )
    parsed = parse_csv_statement(body)
    assert len(parsed.transactions) == 2
    assert parsed.transactions[0].amount_paise == -125000
    assert parsed.transactions[0].balance_paise == 1000000
    assert parsed.transactions[1].amount_paise == 250000
    assert parsed.transactions[1].balance_paise == 1250000

    # Single unsigned amount column: infer direction from running balance.
    header = ["Date", "Narration", "Amount", "Balance"]
    rows = [
        ["01/04/2025", "UPI/1/AMAZON PAY", "500.00 Dr", "9,500.00"],
        ["02/04/2025", "NEFT/2/ACME CORP SALARY", "2,000.00", "11,500.00"],
    ]
    inferred = parse_csv_statement(make_csv_bytes(rows, header))
    assert inferred.transactions[0].amount_paise == -50000
    assert inferred.transactions[1].amount_paise == 200000


def test_csv_parser_skips_summary_footer_rows():
    header = ["Txn Date", "Narration", "Debit", "Credit", "Balance"]
    rows = [
        ["01/04/2025", "UPI/1/AMAZON PAY", "100.00", "", "900.00"],
        ["", "Statement Summary", "", "", "900.00"],
        ["Total", "Grand Total", "100.00", "", ""],
    ]
    parsed = parse_csv_statement(make_csv_bytes(rows, header))
    assert len(parsed.transactions) == 1


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"not a csv at all\njust text\n",
        b"Date,Narration,Withdrawal,Deposit,Balance,UTR\n",
    ],
)
def test_csv_parser_rejects_empty_or_missing_transactions(payload: bytes):
    with pytest.raises(StatementParseError):
        parse_csv_statement(payload)
