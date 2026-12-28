from __future__ import annotations

import tempfile

import pytest

from app.parsing.models import (
    PDFPageLimitError,
    PDFPasswordRequiredError,
    PDFWrongPasswordError,
    StatementParseError,
)
from app.parsing.pdf_parser import parse_pdf_statement

from tests.helpers import STANDARD_PDF_LINES, make_pdf_bytes


def test_parse_plain_digital_pdf_with_pipe_table():
    data = make_pdf_bytes(STANDARD_PDF_LINES)
    parsed = parse_pdf_statement(data)
    assert parsed.file_type == "pdf"
    assert parsed.page_count == 1
    assert len(parsed.transactions) == 3
    assert parsed.redaction_counts.get("account") == 1

    first, second, third = parsed.transactions
    assert first.date == "2025-04-01"
    assert first.amount_paise == -125000
    assert first.balance_paise == 1000000
    assert first.reference == "UTR123456789"
    assert second.date == "2025-04-02"
    assert second.amount_paise == 25000000
    assert second.reference == "RRN998877665"
    assert third.amount_paise == -50000
    assert third.reference == "UTR000111222"

    # Account number from header must not survive in parsed source fields.
    assert "999888777666" not in str(parsed.transactions)


def test_parse_pdf_whitespace_table_with_dr_cr_markers():
    lines = [
        "Date   Narration   Amount   Balance",
        "01/04/2025   UPI/111/SWIGGY/YESB   500.00 Dr   10,000.00",
        "02-Apr-2025   NEFT/222/ACME CORP SALARY   25,000.00 Cr   35,000.00",
    ]
    parsed = parse_pdf_statement(make_pdf_bytes(lines))
    assert len(parsed.transactions) == 2
    assert parsed.transactions[0].amount_paise == -50000
    assert parsed.transactions[1].amount_paise == 2500000
    assert parsed.transactions[1].merchant is not None


def test_pdf_infers_unsigned_amount_direction_from_balance():
    lines = [
        "Date | Narration | Amount | Balance | UTR",
        "01/04/2025 | UPI/111/AMAZON PAY | 1,250.00 Dr | 8,750.00 | UTR111222333",
        "02/04/2025 | NEFT/222/ACME CORP | 3,000.00 | 11,750.00 | UTR444555666",
    ]
    parsed = parse_pdf_statement(make_pdf_bytes(lines))
    assert [t.amount_paise for t in parsed.transactions] == [-125000, 300000]


def test_password_protected_pdf_requires_and_accepts_password(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    secret = "s3cret-PDF-pass!"
    data = make_pdf_bytes(STANDARD_PDF_LINES, password=secret)

    with pytest.raises(PDFPasswordRequiredError):
        parse_pdf_statement(data)
    with pytest.raises(PDFWrongPasswordError) as exc_info:
        parse_pdf_statement(data, password="wrong-password")
    assert "wrong-password" not in str(exc_info.value)
    assert secret not in str(exc_info.value)

    parsed = parse_pdf_statement(data, password=secret)
    assert len(parsed.transactions) == 3
    assert secret not in str(parsed)
    assert secret not in repr(parsed.metadata)
    # Immediate temp-file deletion on both failures and success.
    assert list(tmp_path.iterdir()) == []


def test_pdf_page_limit_and_temp_file_cleanup(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    data = make_pdf_bytes(STANDARD_PDF_LINES, pages=3)
    with pytest.raises(PDFPageLimitError):
        parse_pdf_statement(data, max_pages=2)
    assert list(tmp_path.iterdir()) == []

    parsed = parse_pdf_statement(data, max_pages=3)
    assert parsed.page_count == 3
    assert list(tmp_path.iterdir()) == []


def test_pdf_rejects_scanned_blank_and_non_pdf_data():
    with pytest.raises(StatementParseError):
        parse_pdf_statement(make_pdf_bytes([], blank=True))
    with pytest.raises(StatementParseError):
        parse_pdf_statement(b"not a pdf")
    with pytest.raises(StatementParseError):
        parse_pdf_statement(b"")
