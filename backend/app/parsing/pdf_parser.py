from __future__ import annotations

import os
import re
import tempfile
from typing import Any

import pymupdf

from ..privacy import redact_text
from .common import (
    extract_merchant,
    extract_reference,
    resolve_columns,
)
from .models import (
    PDFPageLimitError,
    PDFPasswordRequiredError,
    PDFWrongPasswordError,
    ParsedStatement,
    ParsedTransaction,
    StatementParseError,
)
from .normalize import (
    AmountParseError,
    DateParseError,
    infer_signs_from_balances,
    parse_amount_paise,
    parse_date,
    parse_signed_amount_paise,
)

_DATE_TOKEN = (
    r"(?:\d{4}-\d{1,2}-\d{1,2}"
    r"|\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}"
    r"|\d{1,2}[\s\-][A-Za-z]{3,9}[\s\-]\d{2,4}"
    r"|[A-Za-z]{3,9}[\s\-]\d{1,2}[\s,\-]+\d{2,4})"
)
_DATE_START_RE = re.compile(rf"^\s*({_DATE_TOKEN})\b\s*(.*)$")
_AMOUNT_FIELD_RE = re.compile(
    r"^(?:(?:₹|Rs\.?|INR)\s*)?[+\-]?\d[\d,]*(?:\.\d+)?\s*(?:Dr|Cr)?\.?$",
    re.IGNORECASE,
)
_NIL_FIELDS = {"", "-", "--", "nil", "N/A", "n/a"}


def _is_nil(value: str) -> bool:
    return value.strip() in _NIL_FIELDS


def _is_amount_field(value: str) -> bool:
    text = value.strip()
    if _is_nil(text):
        return True
    return bool(_AMOUNT_FIELD_RE.match(text))


def _combine_currency_tokens(fields: list[str]) -> list[str]:
    combined: list[str] = []
    for field in fields:
        cleaned = field.strip()
        if cleaned.lower() in {"dr", "cr"} and combined and _AMOUNT_FIELD_RE.match(combined[-1].strip()):
            combined[-1] = f"{combined[-1].strip()} {cleaned}"
        else:
            combined.append(cleaned)
    return combined


def _get_field(fields: list[str], columns: dict[str, int], name: str) -> str:
    idx = columns.get(name)
    if idx is None or idx >= len(fields):
        return ""
    return fields[idx].strip()


def _parse_fields(
    fields: list[str],
    columns: dict[str, int],
    source_index: int,
    raw_line: str,
) -> ParsedTransaction | None:
    if not fields:
        return None
    fields = _combine_currency_tokens(fields)

    if columns and "date" in columns:
        date_idx = columns["date"]
        if date_idx < len(fields):
            try:
                txn_date = parse_date(fields[date_idx]).isoformat()
            except DateParseError:
                txn_date = None
        else:
            txn_date = None
        if txn_date:
            value_date: str | None = None
            value_raw = _get_field(fields, columns, "value_date")
            if value_raw:
                try:
                    value_date = parse_date(value_raw).isoformat()
                except DateParseError:
                    value_date = None
            description = _get_field(fields, columns, "description")
            merchant_raw = _get_field(fields, columns, "merchant")
            if not description:
                description = merchant_raw
            if not description:
                return None
            debit_raw = _get_field(fields, columns, "debit")
            credit_raw = _get_field(fields, columns, "credit")
            amount_raw = _get_field(fields, columns, "amount")
            type_raw = _get_field(fields, columns, "type")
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
                    amount_paise = parse_signed_amount_paise(
                        amount_raw, direction=type_raw or None
                    )
                    if not type_raw and amount_paise > 0 and re.search(
                        r"(?i)\b(?:debit|withdrawal|atm|pos|payment|paid|sent)\b",
                        description,
                    ) and not re.search(
                        r"(?i)\b(?:credit|deposit|refund|reversal)\b", description
                    ):
                        amount_paise = -abs(amount_paise)
            except AmountParseError:
                return None
            if amount_paise == 0:
                return None
            balance_raw = _get_field(fields, columns, "balance")
            balance_paise: int | None = None
            if balance_raw:
                try:
                    balance_paise = parse_amount_paise(balance_raw)
                except AmountParseError:
                    balance_paise = None
            reference = extract_reference(
                description, _get_field(fields, columns, "reference")
            )
            merchant = extract_merchant(description, merchant_raw)
            return _finalize_transaction(
                txn_date, value_date, description, merchant, reference,
                amount_paise, balance_paise, source_index, raw_line,
            )

    # Generic field parsing: find date in the leading columns.
    date_pos: int | None = None
    for idx in range(min(3, len(fields))):
        try:
            parse_date(fields[idx])
            date_pos = idx
            break
        except DateParseError:
            continue
    if date_pos is None:
        return None
    try:
        txn_date = parse_date(fields[date_pos]).isoformat()
    except DateParseError:
        return None

    value_date: str | None = None
    start_desc = date_pos + 1
    if start_desc < len(fields):
        try:
            parsed_next = parse_date(fields[start_desc])
            if parsed_next.isoformat() != txn_date:
                value_date = parsed_next.isoformat()
                start_desc += 1
        except DateParseError:
            pass

    remaining = fields[start_desc:]
    # Identify trailing amount / balance columns.
    suffix: list[str] = []
    while remaining and _is_amount_field(remaining[-1]):
        candidate = remaining[-1].strip()
        if candidate == "" and not suffix:
            remaining.pop()
            continue
        suffix.insert(0, candidate)
        remaining.pop()
        if len(suffix) >= 4:
            break
    # Trim leading nil placeholders that belong to a nil debit/credit column.
    while suffix and _is_nil(suffix[0]) and any(not _is_nil(s) for s in suffix):
        # Keep only one nil placeholder if it is part of a 3-column layout.
        if len(suffix) >= 3:
            break
        suffix.pop(0)

    description = " ".join(part.strip() for part in remaining if part.strip()).strip()
    if not description:
        description = raw_line.strip()
    if not suffix or not any(not _is_nil(s) for s in suffix):
        return None

    balance_paise: int | None = None
    try:
        if len(suffix) >= 3:
            first, second, balance_raw = suffix[-3], suffix[-2], suffix[-1]
            amount_paise = parse_signed_amount_paise(
                None,
                debit=None if _is_nil(first) else first,
                credit=None if _is_nil(second) else second,
            )
            if not _is_nil(balance_raw):
                try:
                    balance_paise = parse_amount_paise(balance_raw)
                except AmountParseError:
                    balance_paise = None
        elif len(suffix) == 2:
            amount_paise = parse_signed_amount_paise(suffix[0])
            if not _is_nil(suffix[1]):
                try:
                    balance_paise = parse_amount_paise(suffix[1])
                except AmountParseError:
                    balance_paise = None
        else:
            amount_paise = parse_signed_amount_paise(suffix[0])
    except AmountParseError:
        return None
    if amount_paise == 0:
        return None

    if amount_paise > 0 and len(suffix) < 3 and not re.search(
        r"(?i)(?:dr|debit|withdraw)\s*$", suffix[0].strip()
    ):
        if re.search(
            r"(?i)\b(?:debit|withdrawal|atm|pos|payment|paid|sent)\b", description
        ) and not re.search(r"(?i)\b(?:credit|deposit|refund|reversal)\b", description):
            amount_paise = -abs(amount_paise)

    reference = extract_reference(description)
    merchant = extract_merchant(description)
    return _finalize_transaction(
        txn_date, value_date, description, merchant, reference,
        amount_paise, balance_paise, source_index, raw_line,
    )


def _finalize_transaction(
    txn_date: str,
    value_date: str | None,
    description_raw: str,
    merchant_raw: str | None,
    reference: str | None,
    amount_paise: int,
    balance_paise: int | None,
    source_index: int,
    raw_line: str,
) -> ParsedTransaction:
    desc_result = redact_text(description_raw)
    merchant_result = redact_text(merchant_raw) if merchant_raw else None
    # Redact raw line too; it is never stored raw.
    sanitized_line = redact_text(raw_line).text
    counts: dict[str, int] = {}
    for result in (desc_result, merchant_result):
        if result is None:
            continue
        for key, value in result.counts.items():
            counts[key] = counts.get(key, 0) + value
    raw_source = {
        "line": sanitized_line,
        "source_index": source_index,
        "redaction_counts": counts,
    }
    return ParsedTransaction(
        date=txn_date,
        value_date=value_date,
        description=desc_result.text,
        merchant=merchant_result.text if merchant_result else None,
        reference=reference,
        amount_paise=amount_paise,
        balance_paise=balance_paise,
        source_index=source_index,
        raw_source=raw_source,
    )


def _split_line(line: str) -> tuple[list[str] | None, str | None]:
    if "|" in line:
        return [part.strip() for part in line.split("|")], "pipe"
    if "\t" in line:
        return [part.strip() for part in line.split("\t")], "tab"
    if re.search(r"\s{2,}", line.strip()):
        return [part.strip() for part in re.split(r"\s{2,}", line.strip())], "wide"
    return None, None


def _parse_pdf_text(text: str) -> list[ParsedTransaction]:
    transactions: list[ParsedTransaction] = []
    columns: dict[str, int] = {}
    source_index = 0
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        fields, _mode = _split_line(line)

        # Detect a pipe/tab/wide-spaced header row.
        if fields is not None:
            candidate_columns = resolve_columns(fields)
            has_date = "date" in candidate_columns or "value_date" in candidate_columns
            has_amount = any(
                key in candidate_columns for key in ("amount", "debit", "credit")
            )
            if has_date and has_amount and not _DATE_START_RE.match(line):
                columns = candidate_columns
                continue

        if fields is not None:
            txn = _parse_fields(fields, columns, source_index, line)
        else:
            match = _DATE_START_RE.match(line)
            if not match:
                continue
            rest = match.group(2).strip()
            tokens = rest.split()
            # Rebuild amount tokens: combine trailing numeric with Dr/Cr tokens.
            suffix: list[str] = []
            desc_tokens = list(tokens)
            while desc_tokens:
                token = desc_tokens[-1]
                if token.lower() in {"dr", "cr"} and len(desc_tokens) >= 2:
                    prev = desc_tokens[-2]
                    if _AMOUNT_FIELD_RE.match(prev) or _AMOUNT_FIELD_RE.match(
                        f"{prev} {token}"
                    ):
                        suffix.insert(0, f"{prev} {token}")
                        desc_tokens = desc_tokens[:-2]
                        continue
                if _is_amount_field(token):
                    if token == "" and not suffix:
                        desc_tokens.pop()
                        continue
                    suffix.insert(0, token)
                    desc_tokens.pop()
                    if len(suffix) >= 4:
                        break
                    continue
                break
            while suffix and _is_nil(suffix[0]) and len(suffix) < 3:
                suffix.pop(0)
            fields = [match.group(1)]
            if desc_tokens:
                fields.append(" ".join(desc_tokens))
            fields.extend(suffix)
            txn = _parse_fields(fields, {}, source_index, line)
        if txn is not None:
            transactions.append(txn)
            source_index += 1
    return transactions


def parse_pdf_statement(
    data: bytes, password: str | None = None, max_pages: int = 50
) -> ParsedStatement:
    if not data:
        raise StatementParseError("empty PDF file")
    if not data.lstrip().startswith(b"%PDF"):
        raise StatementParseError("file is not a valid PDF")

    fd, temp_path = tempfile.mkstemp(prefix="fraudshield_pdf_", suffix=".pdf")
    doc: pymupdf.Document | None = None
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        try:
            doc = pymupdf.open(temp_path)
        except Exception as exc:
            raise StatementParseError("unable to open PDF") from exc

        if doc.needs_pass:
            if not password:
                raise PDFPasswordRequiredError(
                    "PDF is password protected; a password is required"
                )
            try:
                authenticated = doc.authenticate(password)
            except Exception as exc:
                raise PDFWrongPasswordError("invalid PDF password") from exc
            if not authenticated:
                raise PDFWrongPasswordError("invalid PDF password")

        page_count = doc.page_count
        if page_count > max_pages:
            raise PDFPageLimitError(
                f"PDF has {page_count} pages; maximum allowed is {max_pages}"
            )
        if page_count == 0:
            raise StatementParseError("PDF has no pages")

        pages_text: list[str] = []
        try:
            for page_number in range(page_count):
                page = doc.load_page(page_number)
                pages_text.append(page.get_text("text", sort=True) or "")
        except Exception as exc:
            raise StatementParseError("unable to extract PDF text") from exc

        raw_text = "\n".join(pages_text)
        if not raw_text.strip():
            raise StatementParseError(
                "PDF contains no extractable text (scanned PDFs are unsupported)"
            )

        redacted = redact_text(raw_text)
        transactions = _parse_pdf_text(redacted.text)
        if not transactions:
            # Try table extraction before giving up on digital PDFs.
            transactions = _extract_tables(doc)
        if not transactions:
            raise StatementParseError("no valid transactions found in PDF")
        infer_signs_from_balances(transactions)

        aggregate_counts = dict(redacted.counts)
        for txn in transactions:
            for key, value in txn.raw_source.get("redaction_counts", {}).items():
                aggregate_counts[key] = max(aggregate_counts.get(key, 0), value)

        return ParsedStatement(
            transactions=transactions,
            redaction_counts=aggregate_counts,
            file_type="pdf",
            page_count=page_count,
            metadata={"page_count": page_count},
        )
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass
        try:
            os.unlink(temp_path)
        except FileNotFoundError:
            pass
        except OSError:
            pass


def _extract_tables(doc: pymupdf.Document) -> list[ParsedTransaction]:
    transactions: list[ParsedTransaction] = []
    source_index = 0
    for page_number in range(doc.page_count):
        page = doc.load_page(page_number)
        try:
            tables = page.find_tables()
        except Exception:
            continue
        if tables is None:
            continue
        for table in getattr(tables, "tables", []):
            try:
                rows = table.extract()
            except Exception:
                continue
            if not rows:
                continue
            columns = resolve_columns([str(cell or "") for cell in rows[0]])
            header_consumed = False
            for row in rows:
                fields = [str(cell or "").strip() for cell in row]
                line = " | ".join(fields)
                if not header_consumed:
                    candidate = resolve_columns(fields)
                    if "date" in candidate and any(
                        k in candidate for k in ("amount", "debit", "credit")
                    ):
                        columns = candidate
                        header_consumed = True
                        continue
                    header_consumed = True
                txn = _parse_fields(fields, columns, source_index, line)
                if txn is not None:
                    txn.raw_source["page"] = page_number + 1
                    transactions.append(txn)
                    source_index += 1
    return transactions
