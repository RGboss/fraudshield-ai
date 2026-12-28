from __future__ import annotations

import re
from typing import Any


def normalize_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


_COLUMN_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("value_date", ("valuedate", "valdate", "value dt")),
    ("date", ("transactiondate", "txndate", "transdate", "tradate", "postingdate", "bookingdate", "date")),
    (
        "reference",
        (
            "utr",
            "rrn",
            "referencenumber",
            "referenceno",
            "reference",
            "refno",
            "transactionid",
            "txnid",
            "chequeno",
            "cheque",
            "chqno",
            "chqrefno",
            "instruments",
            "bankrefno",
            "upirefno",
        ),
    ),
    ("merchant", ("merchantname", "merchant", "payee", "vendor", "beneficiaryname")),
    (
        "description",
        (
            "transactiondescription",
            "transactionremarks",
            "transactiondetails",
            "description",
            "narration",
            "particulars",
            "details",
            "remarks",
            "narrative",
            "memo",
            "transaction",
        ),
    ),
    ("type", ("debitcredit", "drcr", "transactiontype", "dr/cr", "type")),
    ("debit", ("debitamount", "withdrawalamount", "withdrawalamount", "withdrawalamt", "withdrawalamt", "debitamt", "debit", "withdrawal", "withdrawals", "withdrawl", "paidout", "outflow", "dr")),
    ("credit", ("creditamount", "depositamount", "depositamt", "creditamt", "credit", "deposit", "deposits", "paidin", "inflow", "cr")),
    ("balance", ("closingbalance", "runningbalance", "availablebalance", "balance", "bal")),
    ("amount", ("transactionamount", "txnamount", "amount", "amt")),
]


def resolve_columns(headers: list[Any]) -> dict[str, int]:
    """Map canonical column names to header indices."""
    normalized = [normalize_header(h) for h in headers]
    columns: dict[str, int] = {}
    used: set[int] = set()

    for canonical, aliases in _COLUMN_RULES:
        best: tuple[int, int] | None = None  # (score, index)
        for idx, name in enumerate(normalized):
            if not name or idx in used:
                continue
            if name in {"withdrawal", "deposit"} and canonical in {"debit", "credit"}:
                score = 95
            elif name in aliases:
                score = 100
            else:
                score = 0
                for alias in aliases:
                    if len(alias) >= 3 and alias in name:
                        score = max(score, 70 + len(alias))
                if score == 0:
                    continue
            if canonical == "date" and "value" in name:
                score -= 40
            if canonical == "type" and ("debit" in name and "credit" in name) is False:
                if name in {"debit", "credit"}:
                    continue
            if best is None or score > best[0]:
                best = (score, idx)
        if best is not None and best[0] >= 60:
            columns[canonical] = best[1]
            used.add(best[1])
    return columns


_REF_PATTERNS = [
    re.compile(r"(?i)\b(?:UTR|RRN)\s*(?:NO\.?|NUMBER)?\s*[:#/\-]?\s*([A-Z0-9]{6,25})\b"),
    re.compile(r"(?i)\b(?:REF|REFERENCE|TXN|TRANSACTION)\s*(?:NO\.?|NUMBER|ID)?\s*[:#/\-]?\s*([A-Z0-9]{6,25})\b"),
    re.compile(r"(?i)\bUPI\s*/\s*([A-Z0-9]{8,25})\s*/"),
    re.compile(r"(?i)\b(?:NEFT|RTGS|IMPS)\s*[/\-:]\s*([A-Z0-9]{8,25})\b"),
]

_PREFIX_TOKENS = {
    "UPI",
    "POS",
    "NEFT",
    "RTGS",
    "IMPS",
    "ACH",
    "ATM",
    "MB",
    "NETBANKING",
    "CARD",
    "DEBIT",
    "CREDIT",
    "PAYMENT",
    "PAY",
    "TXN",
    "TRANSACTION",
    "REF",
    "TO",
    "FROM",
    "BY",
    "VIA",
    "INB",
}


def normalize_reference(value: Any) -> str | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw or raw.upper() in {"-", "--", "NA", "N/A", "NONE", "NULL"}:
        return None
    text = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    if not text:
        return None
    return text


def extract_reference(description: Any, reference_column: Any = None) -> str | None:
    direct = normalize_reference(reference_column)
    if direct:
        return direct
    text = str(description or "")
    for pattern in _REF_PATTERNS:
        match = pattern.search(text)
        if match:
            candidate = normalize_reference(match.group(1))
            if candidate and not candidate.isalpha():
                return candidate
    return None


_BANK_CODES = {
    "YESB",
    "HDFC",
    "ICIC",
    "UTIB",
    "SBIN",
    "KKBK",
    "KKBL",
    "PUNB",
    "BARB",
    "CNRB",
    "INDB",
    "IDFB",
    "UBIN",
    "IOBA",
    "BKID",
    "MAHB",
    "PSIB",
    "RATN",
    "VYSA",
    "JAKA",
    "KCCL",
    "AUBL",
    "FDRL",
    "IDIB",
    "SIBL",
    "DCBL",
    "ESFB",
    "JIOB",
    "PAYT",
    "APAY",
    "PHON",
}


def _looks_like_code(token: str) -> bool:
    if not token:
        return True
    if token in _PREFIX_TOKENS:
        return True
    if re.fullmatch(r"[Xx*#]+", token):
        return True
    if re.fullmatch(r"(?i)(?:[0-9]+[A-Za-z]*|[A-Za-z]+[0-9]+)", token) and any(
        ch.isdigit() for ch in token
    ):
        return True
    if token.upper() in _BANK_CODES:
        return True
    if token.isdigit():
        return True
    return False


def extract_merchant(description: Any, merchant_column: Any = None) -> str | None:
    direct = str(merchant_column or "").strip()
    if direct and direct not in {"-", "--"}:
        return re.sub(r"\s+", " ", direct)[:120]

    text = re.sub(r"\s+", " ", str(description or "")).strip()
    if not text:
        return None

    # Tokenise UPI / card / NEFT style narrations on common separators.
    tokens = [t.strip() for t in re.split(r"[/|\\]", text) if t.strip()]
    candidates: list[str] = []
    for token in tokens:
        cleaned = re.sub(r"^(?:UPI|POS|NEFT|RTGS|IMPS|ACH|ATM|INB|MB)[\s\-:]+", "", token, flags=re.I).strip()
        if not cleaned:
            continue
        if " " in cleaned:
            cleaned = re.sub(r"\s+", " ", cleaned)
        words = cleaned.split(" ")
        useful: list[str] = []
        for word in words:
            pure = word.strip(".,:;-()")
            if not pure:
                continue
            if re.search(r"[A-Za-z]", pure) and not re.fullmatch(r"[Xx*]+", pure):
                if not _looks_like_code(pure.upper()):
                    useful.append(pure)
            if len(useful) >= 3:
                break
        if useful:
            candidate = " ".join(useful)
            candidates.append(candidate)

    if candidates:
        # Prefer a token with at least 3 characters, avoid generic words alone.
        for candidate in candidates:
            if len(candidate) >= 2:
                return candidate[:120]

    fallback = re.sub(r"[^A-Za-z\s]", " ", text)
    fallback = re.sub(r"\s+", " ", fallback).strip()
    words = [w for w in fallback.split() if w.upper() not in _PREFIX_TOKENS]
    return " ".join(words[:4])[:120] if words else None


def normalize_merchant(value: Any) -> str:
    text = str(value or "").lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()
