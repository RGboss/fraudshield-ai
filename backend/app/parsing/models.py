from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class StatementParseError(ValueError):
    """Raised when a statement file cannot be parsed."""


class UnsupportedFileTypeError(ValueError):
    pass


class FileTooLargeError(ValueError):
    pass


class PDFPasswordRequiredError(ValueError):
    pass


class PDFWrongPasswordError(ValueError):
    pass


class PDFPageLimitError(ValueError):
    pass


class XLSXPasswordRequiredError(ValueError):
    pass


class XLSXWrongPasswordError(ValueError):
    pass


@dataclass
class ParsedTransaction:
    date: str
    value_date: str | None
    description: str
    merchant: str | None
    reference: str | None
    amount_paise: int
    balance_paise: int | None
    source_index: int
    raw_source: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedStatement:
    transactions: list[ParsedTransaction]
    redaction_counts: dict[str, int] = field(default_factory=dict)
    file_type: str = "csv"
    page_count: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
