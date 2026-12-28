"""Indian date and currency normalisation helpers."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


class DateParseError(ValueError):
    pass


class AmountParseError(ValueError):
    pass


_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_ISO_DATE = re.compile(r"^\s*(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T\s].*)?$")
_DMY_NUMERIC = re.compile(r"^\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\s*$")
_DMY_MONTH_NAME = re.compile(
    r"^\s*(\d{1,2})[\s/\-.]+([A-Za-z]{3,9})[\s/\-.,]+(\d{2,4})\s*$"
)
_MONTH_FIRST = re.compile(
    r"^\s*([A-Za-z]{3,9})[\s/\-.]+(\d{1,2})[\s/\-.,]+(\d{2,4})\s*$"
)


def _normalize_year(year: int) -> int:
    if year >= 100:
        return year
    return 2000 + year if year <= 69 else 1900 + year


def parse_date(value: Any) -> date:
    """Parse common Indian bank statement date formats to ``datetime.date``.

    Indian statements use DD/MM/YYYY (day first). ``DD-MMM-YYYY`` style
    dates (e.g. ``01-Apr-2025``) are also accepted, along with ISO dates.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        raise DateParseError("missing date")
    text = str(value).strip().replace("\u00a0", " ")
    if not text or text.lower() in {"nan", "none", "nat", "-", "--"}:
        raise DateParseError(f"invalid date: {value!r}")

    match = _ISO_DATE.match(text)
    if match:
        year, month, day = (int(g) for g in match.groups())
        try:
            return date(year, month, day)
        except ValueError as exc:
            raise DateParseError(f"invalid date: {value!r}") from exc

    match = _DMY_NUMERIC.match(text)
    if match:
        day, month, year = match.groups()
        try:
            return date(_normalize_year(int(year)), int(month), int(day))
        except ValueError as exc:
            raise DateParseError(f"invalid date: {value!r}") from exc

    match = _DMY_MONTH_NAME.match(text)
    if match:
        day, month_name, year = match.groups()
        month = _MONTHS.get(month_name.lower())
        if month is None:
            raise DateParseError(f"invalid month in date: {value!r}")
        try:
            return date(_normalize_year(int(year)), month, int(day))
        except ValueError as exc:
            raise DateParseError(f"invalid date: {value!r}") from exc

    match = _MONTH_FIRST.match(text)
    if match:
        month_name, day, year = match.groups()
        month = _MONTHS.get(month_name.lower())
        if month is None:
            raise DateParseError(f"invalid month in date: {value!r}")
        try:
            return date(_normalize_year(int(year)), month, int(day))
        except ValueError as exc:
            raise DateParseError(f"invalid date: {value!r}") from exc

    raise DateParseError(f"unsupported date format: {value!r}")


def to_iso_date(value: Any) -> str:
    return parse_date(value).isoformat()


_CURRENCY_PREFIX = re.compile(
    r"(?i)(?:₹|rs\.?|inr|rupees?)\s*", re.IGNORECASE
)
_NUMBER_TOKEN = re.compile(
    r"(?i)(?P<sign>[+\-])?\s*(?P<number>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<multiplier>lakhs?|lacs?|crores?|million|mn)?\s*(?P<dr_cr>dr|cr)?\.?"
)


def parse_amount_paise(value: Any) -> int:
    """Parse an Indian currency value into signed integer paise.

    Supports INR/Rs/₹ prefixes, Indian comma grouping, ``lakh``/``crore``
    multipliers, Dr/Cr suffixes, parenthesised negatives and decimals.
    Withdrawals are returned negative and deposits positive.
    """
    if value is None or (isinstance(value, float) and value != value):
        raise AmountParseError("missing amount")
    if isinstance(value, bool):
        raise AmountParseError("invalid amount")
    if isinstance(value, int):
        return value * 100
    if isinstance(value, float):
        try:
            dec = Decimal(str(value))
        except InvalidOperation as exc:
            raise AmountParseError("invalid amount") from exc
        return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise AmountParseError("invalid amount")
        return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    text = str(value).strip().replace("\u00a0", " ").replace(",", "")
    if not text or text.lower() in {"nan", "none", "-", "--", "nil"}:
        raise AmountParseError(f"invalid amount: {value!r}")

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()

    text = _CURRENCY_PREFIX.sub("", text).strip()
    # Allow trailing "Rs" / "INR" after the number as well.
    text = re.sub(r"(?i)\s*(?:inr|rs\.?|rupees?)\s*$", "", text).strip()
    # Indian statements commonly write amounts as "1,000/-".
    text = re.sub(r"/-\s*$", "", text).strip()
    text = text.replace(",", "")

    match = _NUMBER_TOKEN.fullmatch(text)
    if not match:
        raise AmountParseError(f"invalid amount: {value!r}")

    number = match.group("number")
    if number.count(".") > 1:
        raise AmountParseError(f"invalid amount: {value!r}")
    try:
        dec = Decimal(number)
    except InvalidOperation as exc:
        raise AmountParseError(f"invalid amount: {value!r}") from exc

    multiplier = (match.group("multiplier") or "").lower()
    if multiplier.startswith("lakh") or multiplier.startswith("lac"):
        dec *= Decimal(100_000)
    elif multiplier.startswith("crore"):
        dec *= Decimal(10_000_000)
    elif multiplier in {"million", "mn"}:
        dec *= Decimal(1_000_000)

    if match.group("sign") == "-":
        negative = True
    dr_cr = (match.group("dr_cr") or "").lower()
    if dr_cr == "dr":
        negative = True
    elif dr_cr == "cr":
        negative = False

    paise = int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if negative:
        paise = -abs(paise)
    return paise


def format_paise(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    rupees, fraction = divmod(abs(paise), 100)
    return f"{sign}₹{rupees:,}.{fraction:02d}"


def infer_signs_from_balances(transactions: list[Any]) -> None:
    """Use running-balance deltas to correct ambiguous unsigned amounts.

    Works on objects with ``amount_paise`` and ``balance_paise`` attributes.
    A balance decrease implies a debit (negative) and an increase a credit.
    """
    previous_balance: int | None = None
    for txn in transactions:
        balance = getattr(txn, "balance_paise", None)
        if balance is None:
            previous_balance = None
            continue
        if previous_balance is not None:
            delta = balance - previous_balance
            amount = int(getattr(txn, "amount_paise"))
            if delta != 0 and abs(delta) == abs(amount):
                txn.amount_paise = delta
        previous_balance = balance


def parse_signed_amount_paise(
    amount: Any,
    *,
    debit: Any = None,
    credit: Any = None,
    direction: Any = None,
) -> int:
    """Resolve a statement row into a signed paise amount.

    Signed convention: money leaving the account is negative (debit),
    money entering is positive (credit).
    """
    debit_text = "" if debit is None else str(debit).strip()
    credit_text = "" if credit is None else str(credit).strip()

    def _present(raw: str) -> bool:
        return raw not in {"", "-", "--", "0", "0.0", "0.00", "nil", "NIL"}

    if _present(debit_text):
        try:
            value = parse_amount_paise(debit_text)
        except AmountParseError:
            value = 0
        if value != 0:
            return -abs(value)
    if _present(credit_text):
        try:
            value = parse_amount_paise(credit_text)
        except AmountParseError:
            value = 0
        if value != 0:
            return abs(value)

    if amount is None or str(amount).strip() == "":
        raise AmountParseError("missing amount")

    value = parse_amount_paise(amount)
    normalized_direction = str(direction or "").strip().lower()
    if normalized_direction in {"debit", "dr", "withdrawal", "withdrawl", "out", "payment"}:
        return -abs(value)
    if normalized_direction in {"credit", "cr", "deposit", "in", "receipt"}:
        return abs(value)
    return value
