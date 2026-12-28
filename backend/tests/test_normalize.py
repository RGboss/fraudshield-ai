from __future__ import annotations

from datetime import date

import pytest

from app.parsing.normalize import (
    AmountParseError,
    DateParseError,
    parse_amount_paise,
    parse_date,
    parse_signed_amount_paise,
    to_iso_date,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("01/04/2025", date(2025, 4, 1)),
        ("31/12/2025", date(2025, 12, 31)),
        ("01-04-2025", date(2025, 4, 1)),
        ("01.04.2025", date(2025, 4, 1)),
        ("01-Apr-2025", date(2025, 4, 1)),
        ("01-April-2025", date(2025, 4, 1)),
        ("15-Sept-2025", date(2025, 9, 15)),
        ("01 Apr 2025", date(2025, 4, 1)),
        ("2025-04-01", date(2025, 4, 1)),
        ("01/04/25", date(2025, 4, 1)),
    ],
)
def test_parse_indian_dates(raw: str, expected: date):
    assert parse_date(raw) == expected
    assert to_iso_date(raw) == expected.isoformat()


@pytest.mark.parametrize("raw", ["", "not-a-date", "32/01/2025", "31/02/2025", None])
def test_invalid_dates_raise(raw):
    with pytest.raises(DateParseError):
        parse_date(raw)


@pytest.mark.parametrize(
    ("raw", "expected_paise"),
    [
        ("Rs. 1,23,456.78", 12345678),
        ("INR 1,500", 150000),
        ("₹ 999.50", 99950),
        ("Rs 1,000/-", 100000),
        ("1.5 lakhs", 15000000),
        ("2 Lakh", 20000000),
        ("1.25 crore", 1250000000),
        ("1,000.00 Dr", -100000),
        ("1,000.00 Cr", 100000),
        ("(2,500.25)", -250025),
        ("+1,234", 123400),
        ("-200.25", -20025),
        ("0.005", 1),
        ("500", 50000),
    ],
)
def test_parse_indian_currency_to_integer_paise(raw, expected_paise):
    assert parse_amount_paise(raw) == expected_paise


@pytest.mark.parametrize("raw", ["", "abc", None, "1.2.3"])
def test_invalid_amounts_raise(raw):
    with pytest.raises(AmountParseError):
        parse_amount_paise(raw)


def test_parse_signed_amount_columns():
    assert parse_signed_amount_paise(None, debit="1,250.00") == -125000
    assert parse_signed_amount_paise(None, credit="2.5 lakhs") == 25000000
    assert parse_signed_amount_paise("100.00", direction="DR") == -10000
    assert parse_signed_amount_paise("100.00", direction="credit") == 10000
    assert parse_signed_amount_paise("-100.00") == -10000
    assert parse_signed_amount_paise(None, debit="-", credit="500.00") == 50000
