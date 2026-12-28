"""Fail-closed privacy redaction for financial statement text.

Redacts OTPs, PINs, CVVs, full card numbers and context-labelled account
numbers before any statement content is parsed, stored or returned.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RedactionResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)
    total: int = 0

    @property
    def redacted(self) -> bool:
        return self.total > 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "counts": dict(self.counts),
            "total": self.total,
            "redacted": self.redacted,
        }


_SECRET_LABELS = {
    "otp": r"(?:otp|o\.?t\.?p\.?|one[\s\-]*time\s+(?:password|pin|code|passcode)|verification\s+(?:code|pin)|auth(?:entication)?\s+code)",
    "pin": r"(?:(?:upi|atm|debit|credit|card|transaction|banking|netbanking)\s+)?pin(?!\s*code)",
    "cvv": r"(?:cvv2?|cvc2?|card\s+verification\s+(?:value|code)|(?:card\s+)?security\s+code)",
}

# Label followed by a numeric secret: "OTP: 123456", "UPI PIN is 1234".
_SECRET_AFTER_LABEL = {
    "otp": re.compile(
        rf"(?i)\b{_SECRET_LABELS['otp']}\b\s*(?:is|was|:|=|-|#)?\s*[:#\-=]?\s*(\d{{4,10}})\b"
    ),
    "pin": re.compile(
        rf"(?i)\b{_SECRET_LABELS['pin']}\b\s*(?:is|was|:|=|-|#)?\s*[:#\-=]?\s*(\d{{4,10}})\b"
    ),
    "cvv": re.compile(
        rf"(?i)\b{_SECRET_LABELS['cvv']}\b\s*(?:is|was|:|=|-|#)?\s*[:#\-=]?\s*(\d{{3,4}})\b"
    ),
}

# Secret followed by label: "123456 is your OTP", "1234 as your UPI PIN".
_SECRET_BEFORE_LABEL = {
    "otp": re.compile(
        rf"(?i)\b(\d{{4,10}})\s+(?:is|as)\s+(?:your|the|my)?\s*{_SECRET_LABELS['otp']}\b"
    ),
    "pin": re.compile(
        rf"(?i)\b(\d{{4,10}})\s+(?:is|as)\s+(?:your|the|my)?\s*{_SECRET_LABELS['pin']}\b"
    ),
    "cvv": re.compile(
        rf"(?i)\b(\d{{3,4}})\s+(?:is|as)\s+(?:your|the|my)?\s*{_SECRET_LABELS['cvv']}\b"
    ),
}

_CARD_CANDIDATE = re.compile(r"(?<![\dA-Za-z])(?:\d[ \-]?){12,18}\d(?![\dA-Za-z])")
_ACCOUNT_AFTER_LABEL = re.compile(
    r"(?i)\b(?:account|a/c|acct|account\s+no\.?|account\s+number|acct\s+no\.?|beneficiary\s+a/c)"
    r"\b\s*(?:no\.?|number|#)?\s*(?:is|was)?\s*[:#\-=]?\s*((?:\d[ \-]?){8,17}\d)(?!\d)"
)
_CARD_CONTEXT = re.compile(
    r"(?i)\b(?:card|credit\s+card|debit\s+card|visa|mastercard|rupay|amex|card\s+no\.?|card\s+number)\b"
)


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _luhn_valid(number: str) -> bool:
    if not number.isdigit() or not 13 <= len(number) <= 19:
        return False
    total = 0
    parity = len(number) % 2
    for idx, ch in enumerate(number):
        digit = int(ch)
        if idx % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _replace_secret(
    text: str, pattern: re.Pattern[str], kind: str, counts: dict[str, int]
) -> str:
    def repl(match: re.Match[str]) -> str:
        counts[kind] = counts.get(kind, 0) + 1
        return match.group(0).replace(match.group(1), f"[REDACTED_{kind.upper()}]")

    return pattern.sub(repl, text)


def _redact_cards(text: str, counts: dict[str, int]) -> str:
    def repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        digits = _digits(raw)
        if not 13 <= len(digits) <= 19:
            return raw
        context_start = max(0, match.start() - 40)
        context_end = min(len(text), match.end() + 40)
        has_context = bool(_CARD_CONTEXT.search(text[context_start:context_end]))
        if not (_luhn_valid(digits) or has_context):
            return raw
        counts["card"] = counts.get("card", 0) + 1
        return f"[REDACTED_CARD_{digits[-4:]}]"

    return _CARD_CANDIDATE.sub(repl, text)


def _redact_accounts(text: str, counts: dict[str, int]) -> str:
    def repl(match: re.Match[str]) -> str:
        raw = match.group(1)
        digits = _digits(raw)
        if not 9 <= len(digits) <= 18:
            return match.group(0)
        counts["account"] = counts.get("account", 0) + 1
        return match.group(0).replace(raw, f"[REDACTED_ACCOUNT_{digits[-4:]}]")

    return _ACCOUNT_AFTER_LABEL.sub(repl, text)


def redact_text(text: str | None) -> RedactionResult:
    """Redact sensitive financial identifiers from ``text``.

    The function never raises and always returns a string safe to store or
    return. If the input is not a string it is converted to one first.
    """
    if text is None:
        return RedactionResult(text="", counts={}, total=0)
    if not isinstance(text, str):
        try:
            text = str(text)
        except Exception:
            return RedactionResult(text="[UNREADABLE]", counts={}, total=1)

    counts: dict[str, int] = {}
    redacted = text

    for kind in ("otp", "pin", "cvv"):
        redacted = _replace_secret(
            redacted, _SECRET_AFTER_LABEL[kind], kind, counts
        )
        redacted = _replace_secret(
            redacted, _SECRET_BEFORE_LABEL[kind], kind, counts
        )

    redacted = _redact_cards(redacted, counts)
    redacted = _redact_accounts(redacted, counts)

    total = sum(counts.values())
    return RedactionResult(text=redacted, counts=counts, total=total)


def redact_value(value: Any) -> str:
    return redact_text(value if isinstance(value, str) else str(value)).text


def redact_mapping(mapping: dict[str, Any]) -> tuple[dict[str, Any], dict[str, int]]:
    """Recursively redact every string in a mapping/list."""
    counts: dict[str, int] = {}

    def walk(value: Any) -> Any:
        if isinstance(value, str):
            result = redact_text(value)
            for key, count in result.counts.items():
                counts[key] = counts.get(key, 0) + count
            return result.text
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, tuple):
            return [walk(v) for v in value]
        return value

    return walk(mapping), counts


def merge_counts(target: dict[str, int], incoming: dict[str, int]) -> dict[str, int]:
    for key, value in incoming.items():
        target[key] = target.get(key, 0) + value
    return target
