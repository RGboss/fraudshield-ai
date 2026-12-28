from __future__ import annotations

from typing import Any, Iterable

LARGE_AMOUNT_PAISE = 5_000_000
ROUND_AMOUNT_MIN_PAISE = 100_000
ROUND_AMOUNT_MODULO = 100_000
HIGH_VELOCITY_PAISE = 10_000_000
RAPID_REPEAT_COUNT = 3

FAILED_STATUSES = {
    "FAILED",
    "FAIL",
    "DECLINED",
    "DECLINE",
    "ERROR",
    "CANCELLED",
    "CANCELED",
    "REJECTED",
}

_FLAG_MESSAGES = {
    "LARGE_AMOUNT": "amount exceeds the deterministic large-amount threshold of INR 50,000",
    "RAPID_REPEAT": "merchant appears in three or more successful transactions",
    "ROUND_AMOUNT": "amount is a large round figure (multiples of INR 1,000)",
    "HIGH_VELOCITY": "total successful transaction value exceeds INR 1,00,000",
}

_HIGH_RISK_FLAGS = {"LARGE_AMOUNT", "RAPID_REPEAT", "HIGH_VELOCITY"}


def _status_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().upper()


def normalize_transaction_status(value: Any, default: str = "SUCCESS") -> str:
    text = _status_text(value)
    if not text:
        return default
    if text in {"FAIL", "DECLINED", "DECLINE", "ERROR", "CANCELLED", "CANCELED", "REJECTED"}:
        return "FAILED"
    return text


def is_failed_transaction(txn: dict[str, Any]) -> bool:
    for key in ("transaction_status", "payment_status", "lifecycle", "status"):
        value = _status_text(txn.get(key))
        if not value:
            continue
        if value in FAILED_STATUSES:
            return True
    return False


def parse_anomaly_tokens(value: Any) -> list[str]:
    if value is None:
        return []
    raw_items: list[str] = []
    if isinstance(value, str):
        raw_items = value.replace(";", ",").replace("|", ",").split(",")
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            raw_items.extend(parse_anomaly_tokens(item))
    else:
        raw_items = [str(value)]

    tokens: list[str] = []
    for item in raw_items:
        token = item.strip()
        if not token:
            continue
        code = token.split(":", 1)[0].strip().upper()
        if not code or code == "NONE":
            continue
        if token not in tokens:
            tokens.append(token)
    return tokens


def normalize_anomaly_status(value: Any) -> str:
    tokens = parse_anomaly_tokens(value)
    return ",".join(tokens) if tokens else "NONE"


def _flag_code(token: str) -> str:
    return token.split(":", 1)[0].strip().upper()


def _is_debit(txn: dict[str, Any]) -> bool:
    direction = str(txn.get("direction") or "").strip().lower()
    if direction:
        return direction == "debit"
    return int(txn.get("amount_paise") or 0) < 0


def analyze_transaction(
    txn: dict[str, Any],
    all_transactions: Iterable[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    transactions = list(all_transactions) if all_transactions is not None else [txn]
    if not any(str(item.get("id")) == str(txn.get("id")) for item in transactions):
        transactions.append(txn)

    amount = abs(int(txn.get("amount_paise") or 0))
    failed = is_failed_transaction(txn)
    successful = [item for item in transactions if not is_failed_transaction(item)]

    codes: list[str] = []
    if not failed:
        if amount > LARGE_AMOUNT_PAISE:
            codes.append("LARGE_AMOUNT")

        merchant = str(txn.get("merchant") or "").strip().lower()
        if merchant:
            repeat_count = sum(
                1
                for item in successful
                if str(item.get("merchant") or "").strip().lower() == merchant
            )
            if repeat_count >= RAPID_REPEAT_COUNT:
                codes.append("RAPID_REPEAT")

        if amount >= ROUND_AMOUNT_MIN_PAISE and amount % ROUND_AMOUNT_MODULO == 0:
            codes.append("ROUND_AMOUNT")

        total_value = sum(abs(int(item.get("amount_paise") or 0)) for item in successful)
        if total_value > HIGH_VELOCITY_PAISE:
            codes.append("HIGH_VELOCITY")

    explicit = parse_anomaly_tokens(txn.get("anomaly_status"))
    if txn.get("anomaly_flags"):
        for token in parse_anomaly_tokens(txn.get("anomaly_flags")):
            if token not in explicit:
                explicit.append(token)

    tokens = list(codes)
    for token in explicit:
        code = _flag_code(token)
        if code and code not in {_flag_code(existing) for existing in tokens}:
            tokens.append(token)

    flag_codes = [_flag_code(token) for token in tokens]
    details = []
    for token, code in zip(tokens, flag_codes):
        detail = token.split(":", 1)[1] if ":" in token else None
        entry: dict[str, Any] = {
            "code": code,
            "message": _FLAG_MESSAGES.get(code, _FLAG_MESSAGES.get("CUSTOM", "deterministic anomaly flag")),
        }
        if detail:
            entry["detail"] = detail
        details.append(entry)

    status = ",".join(tokens) if tokens else "NONE"
    code_set = set(flag_codes)
    if code_set & _HIGH_RISK_FLAGS:
        risk_level = "high"
    elif code_set:
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "status": status,
        "flags": flag_codes,
        "tokens": tokens,
        "details": details,
        "risk_level": risk_level,
        "failed": failed,
        "is_debit": _is_debit(txn),
    }
