from __future__ import annotations

import csv
import io
import re
from typing import Any

import pandas as pd

from ..privacy import redact_mapping, redact_text
from .common import extract_merchant, extract_reference, resolve_columns
from .models import ParsedStatement, ParsedTransaction, StatementParseError
from .normalize import (
    AmountParseError,
    DateParseError,
    infer_signs_from_balances,
    parse_amount_paise,
    parse_date,
    parse_signed_amount_paise,
)


def _detect_delimiter(header_line: str) -> str:
    counts = {delim: header_line.count(delim) for delim in [",", ";", "\t", "|"]}
    return max(counts, key=counts.get) if max(counts.values()) > 0 else ","


def _find_header_index(lines: list[str]) -> int:
    for idx, line in enumerate(lines[:40]):
        if not line.strip():
            continue
        delimiter = _detect_delimiter(line)
        try:
            fields = next(csv.reader([line], delimiter=delimiter))
        except Exception:
            fields = line.split(delimiter)
        columns = resolve_columns(fields)
        has_date = "date" in columns or "value_date" in columns
        has_description = "description" in columns or "merchant" in columns
        has_amount = any(k in columns for k in ("amount", "debit", "credit"))
        if has_date and has_description and has_amount:
            return idx
    return -1


def _get(row: list[str], columns: dict[str, int], name: str) -> str:
    idx = columns.get(name)
    if idx is None or idx >= len(row):
        return ""
    return str(row[idx] or "").strip()


_PARTIAL_NUMBER = re.compile(r"^(?:₹|Rs\.?|INR)?\s*[+\-]?\d[\d,]*$", re.IGNORECASE)
_NUMBER_CONTINUATION = re.compile(
    r"^\d[\d,]*(?:\.\d+)?\s*(?:Dr|Cr)?\.?$", re.IGNORECASE
)


def _repair_row(fields: list[str], expected_len: int) -> list[str]:
    """Repair unquoted comma-grouped amounts such as 1,250.00."""
    if len(fields) <= expected_len:
        return list(fields) + [""] * (expected_len - len(fields))
    extra = len(fields) - expected_len
    repaired: list[str] = []
    index = 0
    while index < len(fields):
        current = str(fields[index] if fields[index] is not None else "").strip()
        if extra > 0 and index + 1 < len(fields):
            following = str(
                fields[index + 1] if fields[index + 1] is not None else ""
            ).strip()
            if (
                current
                and following
                and "." not in current
                and _PARTIAL_NUMBER.match(current)
                and _NUMBER_CONTINUATION.match(following)
            ):
                combined = f"{current},{following}"
                try:
                    parse_amount_paise(combined)
                except AmountParseError:
                    pass
                else:
                    repaired.append(combined)
                    index += 2
                    extra -= 1
                    continue
        repaired.append(current)
        index += 1
    if len(repaired) < expected_len:
        repaired.extend([""] * (expected_len - len(repaired)))
    if len(repaired) > expected_len:
        repaired = repaired[:expected_len]
    return repaired


def _parse_row(
    row: list[str], columns: dict[str, int], source_index: int, raw_headers: list[str]
) -> ParsedTransaction | None:
    raw_date = _get(row, columns, "date") or _get(row, columns, "value_date")
    if not raw_date:
        return None
    try:
        txn_date = parse_date(raw_date).isoformat()
    except DateParseError:
        return None

    value_date_raw = _get(row, columns, "value_date")
    value_date: str | None = None
    if value_date_raw:
        try:
            value_date = parse_date(value_date_raw).isoformat()
        except DateParseError:
            value_date = None

    description_raw = _get(row, columns, "description")
    merchant_raw = _get(row, columns, "merchant")
    if not description_raw and merchant_raw:
        description_raw = merchant_raw
    if not description_raw:
        return None

    debit_raw = _get(row, columns, "debit")
    credit_raw = _get(row, columns, "credit")
    amount_raw = _get(row, columns, "amount")
    type_raw = _get(row, columns, "type")

    try:
        if "debit" in columns or "credit" in columns:
            amount_paise = parse_signed_amount_paise(
                amount_raw or None,
                debit=debit_raw or None,
                credit=credit_raw or None,
                direction=type_raw or None,
            )
        else:
            if not amount_raw:
                return None
            # Explicit Dr/Cr suffix or column type overrides keyword heuristics.
            amount_paise = parse_signed_amount_paise(
                amount_raw, direction=type_raw or None
            )
            if type_raw:
                pass
            elif amount_paise > 0 and re.search(
                r"(?i)\b(?:debit|withdrawal|atm|pos|payment|paid|sent)\b",
                description_raw,
            ) and not re.search(r"(?i)\b(?:credit|deposit|refund|reversal)\b", description_raw):
                amount_paise = -abs(amount_paise)
    except AmountParseError:
        return None

    if amount_paise == 0:
        return None

    balance_paise: int | None = None
    balance_raw = _get(row, columns, "balance")
    if balance_raw:
        try:
            balance_paise = parse_amount_paise(balance_raw)
        except AmountParseError:
            balance_paise = None

    reference = extract_reference(description_raw, _get(row, columns, "reference"))
    merchant = extract_merchant(description_raw, merchant_raw)

    raw_source = {
        header: (row[idx].strip() if idx < len(row) and row[idx] is not None else "")
        for idx, header in enumerate(raw_headers)
        if header
    }
    sanitized_raw, raw_counts = redact_mapping(raw_source)
    description_result = redact_text(description_raw)
    merchant_result = redact_text(merchant) if merchant else None
    # Merge counts from individual fields; raw_source includes the same text, so
    # avoid double counting by deriving the aggregate from sanitized fields.
    counts: dict[str, int] = {}
    for result in (description_result, merchant_result):
        if result is not None:
            for key, value in result.counts.items():
                counts[key] = counts.get(key, 0) + value
    for key, value in raw_counts.items():
        counts[key] = max(counts.get(key, 0), value)

    sanitized_raw["redaction_counts"] = dict(counts)
    return ParsedTransaction(
        date=txn_date,
        value_date=value_date,
        description=description_result.text,
        merchant=merchant_result.text if merchant_result else None,
        reference=reference,
        amount_paise=amount_paise,
        balance_paise=balance_paise,
        source_index=source_index,
        raw_source=sanitized_raw,
    )


def parse_csv_statement(data: bytes) -> ParsedStatement:
    if not data.strip():
        raise StatementParseError("empty CSV file")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise StatementParseError("unable to decode CSV file") from exc

    # Redact the entire file before parsing so raw secrets never enter parser
    # state, logs, or stored source fields.
    redacted_text = redact_text(text)
    text = redacted_text.text
    document_counts = dict(redacted_text.counts)

    lines = text.splitlines()
    header_idx = _find_header_index(lines)
    if header_idx < 0:
        raise StatementParseError(
            "could not find a CSV header with date, description and amount columns"
        )

    header_line = lines[header_idx]
    delimiter = _detect_delimiter(header_line)
    body = "\n".join(lines[header_idx:])
    try:
        raw_rows = list(csv.reader(io.StringIO(body), delimiter=delimiter))
    except csv.Error as exc:
        raise StatementParseError("failed to parse CSV") from exc
    if not raw_rows:
        raise StatementParseError("CSV contains no data rows")

    headers = [str(col).strip() for col in raw_rows[0]]
    data_rows: list[list[str]] = []
    for raw in raw_rows[1:]:
        if not any(str(cell).strip() for cell in raw):
            continue
        data_rows.append(_repair_row(list(raw), len(headers)))
    if not data_rows:
        raise StatementParseError("CSV contains no data rows")

    frame = pd.DataFrame(data_rows, dtype=str)
    if frame.empty:
        raise StatementParseError("CSV contains no data rows")

    columns = resolve_columns(headers)
    if "date" not in columns and "value_date" not in columns:
        raise StatementParseError("CSV is missing a date column")

    transactions: list[ParsedTransaction] = []
    aggregate_counts: dict[str, int] = dict(document_counts)
    for row_index, values in enumerate(frame.itertuples(index=False, name=None)):
        raw_row = ["" if value is None else str(value) for value in values]
        txn = _parse_row(raw_row, columns, row_index, headers)
        if txn is None:
            continue
        transactions.append(txn)
        for key, value in txn.raw_source.get("redaction_counts", {}).items():
            aggregate_counts[key] = max(aggregate_counts.get(key, 0), value)

    infer_signs_from_balances(transactions)
    if not transactions:
        raise StatementParseError("no valid transactions found in CSV")

    return ParsedStatement(
        transactions=transactions,
        redaction_counts=aggregate_counts,
        file_type="csv",
        metadata={"row_count": len(transactions)},
    )
