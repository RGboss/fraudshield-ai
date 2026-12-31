from __future__ import annotations

import io
from datetime import date, datetime
from typing import Any

import msoffcrypto
import pandas as pd
from msoffcrypto import exceptions as office_exceptions

from ..privacy import redact_text
from .common import resolve_columns
from .csv_parser import _parse_row
from .models import (
    ParsedStatement,
    ParsedTransaction,
    StatementParseError,
    XLSXPasswordRequiredError,
    XLSXWrongPasswordError,
)
from .normalize import infer_signs_from_balances


def _cell_to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if value != value:
            return ""
        if value.is_integer():
            return str(int(value))
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value).strip()


def _find_header_index(rows: list[list[str]]) -> int:
    for idx, row in enumerate(rows[:40]):
        if not any(cell.strip() for cell in row):
            continue
        columns = resolve_columns(row)
        has_date = "date" in columns or "value_date" in columns
        has_description = "description" in columns or "merchant" in columns
        has_amount = any(k in columns for k in ("amount", "debit", "credit"))
        if has_date and has_description and has_amount:
            return idx
    return -1


def _unlock_xlsx(data: bytes, password: str | None) -> bytes:
    try:
        office_file = msoffcrypto.OfficeFile(io.BytesIO(data))
    except office_exceptions.FileFormatError:
        return data
    except Exception as exc:
        raise StatementParseError("failed to parse XLSX") from exc
    try:
        encrypted = office_file.is_encrypted()
    except Exception as exc:
        raise StatementParseError("failed to parse XLSX") from exc
    if not encrypted:
        return data
    if not password:
        raise XLSXPasswordRequiredError(
            "XLSX is password protected; a password is required"
        )
    try:
        office_file.load_key(password=password, verify_password=True)
        decrypted = io.BytesIO()
        office_file.decrypt(decrypted)
    except office_exceptions.InvalidKeyError as exc:
        raise XLSXWrongPasswordError("invalid XLSX password") from exc
    except office_exceptions.DecryptionError as exc:
        raise XLSXWrongPasswordError("invalid XLSX password") from exc
    except Exception as exc:
        raise StatementParseError("failed to decrypt XLSX") from exc
    return decrypted.getvalue()


def parse_xlsx_statement(
    data: bytes, password: str | None = None
) -> ParsedStatement:
    if not data.strip():
        raise StatementParseError("empty XLSX file")
    unlocked = _unlock_xlsx(data, password)
    try:
        frame = pd.read_excel(
            io.BytesIO(unlocked),
            header=None,
            engine="openpyxl",
            dtype=object,
        )
    except Exception as exc:
        raise StatementParseError("failed to parse XLSX") from exc
    if frame.empty:
        raise StatementParseError("XLSX contains no data rows")

    document_counts: dict[str, int] = {}
    rows: list[list[str]] = []
    for values in frame.itertuples(index=False, name=None):
        row: list[str] = []
        for value in values:
            text = _cell_to_text(value)
            if text:
                redacted = redact_text(text)
                text = redacted.text
                for key, count in redacted.counts.items():
                    document_counts[key] = document_counts.get(key, 0) + count
            row.append(text)
        rows.append(row)

    header_idx = _find_header_index(rows)
    if header_idx < 0:
        raise StatementParseError(
            "could not find an XLSX header with date, description and amount columns"
        )

    headers = [str(cell).strip() for cell in rows[header_idx]]
    columns = resolve_columns(headers)
    if "date" not in columns and "value_date" not in columns:
        raise StatementParseError("XLSX is missing a date column")

    width = len(headers)
    data_rows: list[list[str]] = []
    for raw in rows[header_idx + 1 :]:
        if not any(cell.strip() for cell in raw):
            continue
        if len(raw) < width:
            raw = raw + [""] * (width - len(raw))
        elif len(raw) > width:
            raw = raw[:width]
        data_rows.append(raw)
    if not data_rows:
        raise StatementParseError("XLSX contains no data rows")

    transactions: list[ParsedTransaction] = []
    aggregate_counts: dict[str, int] = dict(document_counts)
    for row_index, raw_row in enumerate(data_rows):
        txn = _parse_row(raw_row, columns, row_index, headers)
        if txn is None:
            continue
        transactions.append(txn)
        for key, value in txn.raw_source.get("redaction_counts", {}).items():
            aggregate_counts[key] = max(aggregate_counts.get(key, 0), value)

    infer_signs_from_balances(transactions)
    if not transactions:
        raise StatementParseError("no valid transactions found in XLSX")

    return ParsedStatement(
        transactions=transactions,
        redaction_counts=aggregate_counts,
        file_type="xlsx",
        metadata={"row_count": len(transactions)},
    )
