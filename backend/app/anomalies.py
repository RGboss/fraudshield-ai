from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta
from statistics import mean
from typing import Any, Iterable

from .categorize import derive_category
from .parsing.common import extract_merchant, normalize_merchant
from .parsing.normalize import parse_date

LARGE_AMOUNT_PAISE = 5_000_000
ROUND_AMOUNT_MIN_PAISE = 100_000
ROUND_AMOUNT_MODULO = 100_000
HIGH_VELOCITY_PAISE = 10_000_000
RAPID_REPEAT_COUNT = 3

FIRST_TIME_PAYEE_PAISE = 200_000
PROBE_MIN_PAISE = 100
PROBE_MAX_PAISE = 1_000
PROBE_WINDOW_SECONDS = 30 * 60
DRAIN_MIN_PAISE = 100_000
CATEGORY_BASELINE_WINDOW_DAYS = 30
CATEGORY_BASELINE_MULTIPLIER = 3.0
CATEGORY_BASELINE_MIN_HISTORY = 1
STRUCTURING_WINDOW_HOURS = 24
STRUCTURING_LIMITS_PAISE = (1_000_000, 5_000_000, 10_000_000)
STRUCTURING_LIMIT_LOWER_RATIO = 0.95
STRUCTURING_MIN_COUNT = 2
RECURRING_MIN_PRIOR = 2
RECURRING_INCREASE_RATIO = 0.20
RECURRING_CYCLE_DEVIATION_RATIO = 0.50
OUTLIER_MIN_TRANSACTIONS = 20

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

_UPI_ID_RE = re.compile(r"\b[A-Za-z0-9][A-Za-z0-9._-]{1,}@[A-Za-z][A-Za-z0-9.-]{1,}\b")

_FLAG_MESSAGES = {
    "LARGE_AMOUNT": "amount exceeds the deterministic large-amount threshold of INR 50,000",
    "RAPID_REPEAT": "merchant appears in three or more successful transactions",
    "ROUND_AMOUNT": "amount is a large round figure (multiples of INR 1,000)",
    "HIGH_VELOCITY": "total successful transaction value exceeds INR 1,00,000",
    "FIRST_TIME_PAYEE": "debit above INR 2,000 to an unseen payee or UPI ID",
    "PROBE_THEN_DRAIN": "small probe debit was followed within 30 minutes by a large debit to the same payee",
    "CATEGORY_BASELINE_EXCEEDED": "amount exceeds three times the 30-day median for this category",
    "GHOST_DEBIT": "statement debit has no matching notification or a failed notification settled",
    "STRUCTURING": "multiple debits just below a round reporting limit occur within 24 hours",
    "RECURRING_CREEP": "recurring merchant debit increased by more than 20% or arrived outside its usual cycle",
    "STATISTICAL_OUTLIER": "transaction amount is a statistical outlier across the transaction history",
}

_HIGH_RISK_FLAGS = {
    "LARGE_AMOUNT",
    "RAPID_REPEAT",
    "HIGH_VELOCITY",
    "FIRST_TIME_PAYEE",
    "PROBE_THEN_DRAIN",
    "GHOST_DEBIT",
    "STRUCTURING",
}

_HIGH_RISK_WEIGHT = 0.6
_MEDIUM_RISK_WEIGHT = 0.35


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


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.replace(tzinfo=None)
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.replace(tzinfo=None)
        return parsed
    except ValueError:
        pass
    try:
        day = parse_date(text)
    except Exception:
        return None
    match = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(am|pm)?", text, re.IGNORECASE)
    if not match:
        return datetime(day.year, day.month, day.day)
    hour = int(match.group(1))
    minute = int(match.group(2))
    second = int(match.group(3) or 0)
    meridiem = (match.group(4) or "").lower()
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59 or second > 59:
        return datetime(day.year, day.month, day.day)
    return datetime(day.year, day.month, day.day, hour, minute, second)


def _sort_key(txn: dict[str, Any]) -> tuple[datetime, int, str]:
    return (
        _parse_datetime(txn.get("date")) or datetime.min,
        int(txn.get("source_index") or 0),
        str(txn.get("id") or ""),
    )


def _same_transaction(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_id = left.get("id")
    right_id = right.get("id")
    if left_id is not None and right_id is not None:
        return str(left_id) == str(right_id)
    return left is right


def _upi_ids(txn: dict[str, Any]) -> set[str]:
    text = " ".join(
        str(txn.get(key) or "") for key in ("merchant", "description", "reference")
    )
    return {match.group(0).lower() for match in _UPI_ID_RE.finditer(text)}


def _payee_names(txn: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    merchant = normalize_merchant(txn.get("merchant"))
    if merchant:
        names.add(merchant)
    else:
        extracted = normalize_merchant(
            extract_merchant(txn.get("description"), txn.get("merchant"))
        )
        if extracted:
            names.add(extracted)
    return names


def _payee_description(txn: dict[str, Any]) -> str:
    return normalize_merchant(txn.get("description") or txn.get("reference"))


def _same_payee(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_upi = _upi_ids(left)
    right_upi = _upi_ids(right)
    if left_upi and right_upi and left_upi & right_upi:
        return True
    left_names = _payee_names(left)
    right_names = _payee_names(right)
    if left_names and right_names:
        if left_names & right_names:
            return True
        for a in left_names:
            for b in right_names:
                if a and b and (a in b or b in a):
                    return True
    left_desc = _payee_description(left)
    right_desc = _payee_description(right)
    if left_names and right_desc:
        for name in left_names:
            if name and name in right_desc:
                return True
    if right_names and left_desc:
        for name in right_names:
            if name and name in left_desc:
                return True
    if not left_names and not right_names and not (left_upi and right_upi):
        return bool(left_desc and right_desc and left_desc == right_desc)
    if left_desc and right_desc and (left_names & right_names if left_names and right_names else False):
        return True
    return False


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _quantile(sorted_values: list[float], fraction: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    position = (len(sorted_values) - 1) * fraction
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return float(sorted_values[lower])
    weight = position - lower
    return float(sorted_values[lower] * (1.0 - weight) + sorted_values[upper] * weight)


def _outlier_metadata(
    transactions: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], str | None]:
    included = [txn for txn in transactions if not is_failed_transaction(txn)]
    if len(transactions) < OUTLIER_MIN_TRANSACTIONS or len(included) < 2:
        return {}, None
    amounts = [abs(int(txn.get("amount_paise") or 0)) for txn in included]
    scores = _score_amounts(amounts)
    method = scores["method"]
    mapping: dict[str, dict[str, Any]] = {}
    for index, txn in enumerate(included):
        key = str(txn.get("id")) if txn.get("id") is not None else f"__index_{index}__"
        mapping[key] = {
            "score": scores["scores"][index],
            "outlier": scores["outliers"][index],
            "method": method,
        }
    return mapping, method


def _score_amounts(amounts: list[int]) -> dict[str, Any]:
    try:
        from sklearn.ensemble import IsolationForest  # type: ignore

        features = [[float(value)] for value in amounts]
        model = IsolationForest(
            n_estimators=100, contamination="auto", random_state=42
        )
        model.fit(features)
        predictions = model.predict(features)
        raw = model.decision_function(features)
        low = min(raw)
        high = max(raw)
        if high > low:
            scores = [float((high - value) / (high - low)) for value in raw]
        else:
            scores = [0.5 for _ in amounts]
        return {
            "method": "isolation_forest",
            "scores": [round(min(1.0, max(0.0, value)), 4) for value in scores],
            "outliers": [bool(prediction == -1) for prediction in predictions],
        }
    except Exception:
        pass

    numeric = [float(value) for value in amounts]
    med = _median(numeric)
    deviations = [abs(value - med) for value in numeric]
    mad = _median(deviations)
    average = mean(numeric)
    variance = sum((value - average) ** 2 for value in numeric) / len(numeric)
    stddev = math.sqrt(variance)
    ordered = sorted(numeric)
    q1 = _quantile(ordered, 0.25)
    q3 = _quantile(ordered, 0.75)
    iqr = q3 - q1
    lower_fence = q1 - 1.5 * iqr
    upper_fence = q3 + 1.5 * iqr

    scores: list[float] = []
    outliers: list[bool] = []
    for value in numeric:
        if mad > 0:
            z_score = 0.6745 * (value - med) / mad
        elif stddev > 0:
            z_score = (value - average) / stddev
        else:
            z_score = 0.0
        z_component = min(1.0, abs(z_score) / 5.0)
        fence_outlier = False
        fence_component = 0.0
        if iqr > 0:
            if value > upper_fence:
                fence_outlier = True
                fence_component = min(1.0, 0.5 + (value - upper_fence) / (2.0 * iqr))
            elif value < lower_fence:
                fence_outlier = True
                fence_component = min(1.0, 0.5 + (lower_fence - value) / (2.0 * iqr))
        is_outlier = abs(z_score) >= 3.5 or fence_outlier
        score = max(z_component, fence_component)
        if is_outlier:
            score = max(score, 0.75)
        scores.append(round(min(1.0, max(0.0, score)), 4))
        outliers.append(bool(is_outlier))
    return {"method": "zscore_iqr", "scores": scores, "outliers": outliers}


def _first_time_payee(
    txn: dict[str, Any],
    transactions: list[dict[str, Any]],
    amount: int,
    current_key: tuple[datetime, int, str],
) -> bool:
    if amount <= FIRST_TIME_PAYEE_PAISE:
        return False
    for item in transactions:
        if _same_transaction(item, txn):
            continue
        if _sort_key(item) >= current_key:
            continue
        if _same_payee(txn, item):
            return False
    return True


def _probe_then_drain(
    txn: dict[str, Any],
    transactions: list[dict[str, Any]],
    amount: int,
    current_key: tuple[datetime, int, str],
) -> str | None:
    if amount < DRAIN_MIN_PAISE:
        return None
    current_dt = _parse_datetime(txn.get("date"))
    if current_dt is None:
        return None
    for item in transactions:
        if _same_transaction(item, txn):
            continue
        item_dt = _parse_datetime(item.get("date"))
        if _sort_key(item) >= current_key and item_dt != current_dt:
            continue
        if is_failed_transaction(item) or not _is_debit(item):
            continue
        probe_amount = abs(int(item.get("amount_paise") or 0))
        if probe_amount < PROBE_MIN_PAISE or probe_amount > PROBE_MAX_PAISE:
            continue
        if not _same_payee(txn, item):
            continue
        probe_dt = item_dt
        if probe_dt is None:
            continue
        delta = (current_dt - probe_dt).total_seconds()
        if 0 <= delta <= PROBE_WINDOW_SECONDS:
            minutes = int(delta // 60)
            return f"probe of INR {probe_amount / 100:.2f} occurred {minutes} min earlier"
    return None


def _category_baseline(
    txn: dict[str, Any],
    transactions: list[dict[str, Any]],
    amount: int,
    current_key: tuple[datetime, int, str],
) -> str | None:
    if not _is_debit(txn):
        return None
    category = derive_category(txn)
    current_dt = _parse_datetime(txn.get("date"))
    if current_dt is None:
        return None
    history: list[float] = []
    for item in transactions:
        if _same_transaction(item, txn):
            continue
        if _sort_key(item) >= current_key:
            continue
        if is_failed_transaction(item) or not _is_debit(item):
            continue
        if derive_category(item) != category:
            continue
        item_dt = _parse_datetime(item.get("date"))
        if item_dt is None:
            continue
        delta_days = (current_dt.date() - item_dt.date()).days
        if delta_days < 0 or delta_days > CATEGORY_BASELINE_WINDOW_DAYS:
            continue
        history.append(float(abs(int(item.get("amount_paise") or 0))))
    if len(history) < CATEGORY_BASELINE_MIN_HISTORY:
        return None
    baseline = _median(history)
    if baseline <= 0:
        return None
    if amount > baseline * CATEGORY_BASELINE_MULTIPLIER:
        return (
            f"category {category} 30-day median is INR {baseline / 100:.2f}"
        )
    return None


def _structuring_limit(amount: int) -> int | None:
    for limit in STRUCTURING_LIMITS_PAISE:
        lower = int(limit * STRUCTURING_LIMIT_LOWER_RATIO)
        if lower <= amount <= limit:
            return limit
    return None


def _structuring(
    txn: dict[str, Any],
    transactions: list[dict[str, Any]],
    amount: int,
) -> str | None:
    if not _is_debit(txn):
        return None
    limit = _structuring_limit(amount)
    if limit is None:
        return None
    current_dt = _parse_datetime(txn.get("date"))
    if current_dt is None:
        return None
    count = 0
    counterparties: list[str] = []
    for item in transactions:
        if is_failed_transaction(item) or not _is_debit(item):
            continue
        item_amount = abs(int(item.get("amount_paise") or 0))
        if _structuring_limit(item_amount) != limit:
            continue
        item_dt = _parse_datetime(item.get("date"))
        if item_dt is None:
            continue
        if abs((item_dt - current_dt).total_seconds()) > STRUCTURING_WINDOW_HOURS * 3600:
            continue
        count += 1
        if count <= STRUCTURING_MIN_COUNT and item.get("id") is not None:
            counterparties.append(str(item.get("id")))
    if count >= STRUCTURING_MIN_COUNT:
        return (
            f"{count} debits near INR {limit / 100:,.0f} within "
            f"{STRUCTURING_WINDOW_HOURS}h"
        )
    return None


def _recurring_creep(
    txn: dict[str, Any],
    transactions: list[dict[str, Any]],
    amount: int,
    current_key: tuple[datetime, int, str],
) -> list[str]:
    if not _is_debit(txn):
        return []
    prior: list[dict[str, Any]] = []
    for item in transactions:
        if _same_transaction(item, txn):
            continue
        if _sort_key(item) >= current_key:
            continue
        if is_failed_transaction(item) or not _is_debit(item):
            continue
        if _same_payee(txn, item):
            prior.append(item)
    if len(prior) < RECURRING_MIN_PRIOR:
        return []
    prior.sort(key=_sort_key)
    reasons: list[str] = []
    prior_amounts = [abs(int(item.get("amount_paise") or 0)) for item in prior]
    previous_amount = prior_amounts[-1]
    if previous_amount > 0 and amount > previous_amount * (1.0 + RECURRING_INCREASE_RATIO):
        reasons.append(
            f"amount rose {((amount / previous_amount) - 1.0) * 100:.1f}% "
            "versus previous debit"
        )
    current_dt = _parse_datetime(txn.get("date"))
    prior_dts = [_parse_datetime(item.get("date")) for item in prior]
    if current_dt is not None and all(dt is not None for dt in prior_dts):
        intervals = [
            (prior_dts[index] - prior_dts[index - 1]).total_seconds()  # type: ignore[operator]
            for index in range(1, len(prior_dts))
            if prior_dts[index] is not None and prior_dts[index - 1] is not None
        ]
        intervals = [value for value in intervals if value > 0]
        if intervals:
            cycle = _median(intervals)
            if cycle > 0:
                current_interval = (current_dt - prior_dts[-1]).total_seconds()  # type: ignore[operator]
                if current_interval > 0:
                    deviation = abs(current_interval - cycle)
                    if deviation > max(
                        cycle * RECURRING_CYCLE_DEVIATION_RATIO, 24 * 3600
                    ):
                        reasons.append("debit arrived outside its usual cycle")
    return reasons


def compute_outlier_scores(
    transactions: Iterable[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], str | None]:
    return _outlier_metadata(list(transactions))


def _risk_score(codes: list[str], outlier_score: float) -> float:
    score = 0.0
    for code in codes:
        weight = _HIGH_RISK_WEIGHT if code in _HIGH_RISK_FLAGS else _MEDIUM_RISK_WEIGHT
        score = 1.0 - (1.0 - score) * (1.0 - weight)
    if outlier_score > 0:
        score = max(score, outlier_score * 0.6)
        if "STATISTICAL_OUTLIER" in codes:
            score = max(score, outlier_score)
    return round(min(1.0, max(0.0, score)), 4)


def analyze_transaction(
    txn: dict[str, Any],
    all_transactions: Iterable[dict[str, Any]] | None = None,
    *,
    outlier_scores: dict[str, dict[str, Any]] | None = None,
    outlier_method: str | None = None,
) -> dict[str, Any]:
    transactions = list(all_transactions) if all_transactions is not None else [txn]
    if not any(_same_transaction(item, txn) for item in transactions):
        transactions.append(txn)

    amount = abs(int(txn.get("amount_paise") or 0))
    failed = is_failed_transaction(txn)
    successful = [item for item in transactions if not is_failed_transaction(item)]
    current_key = _sort_key(txn)

    codes: list[str] = []
    code_details: dict[str, str] = {}
    outlier_score = 0.0
    resolved_outlier_method: str | None = None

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

        if _is_debit(txn) and _first_time_payee(txn, transactions, amount, current_key):
            codes.append("FIRST_TIME_PAYEE")

        probe_detail = _probe_then_drain(txn, transactions, amount, current_key)
        if probe_detail:
            codes.append("PROBE_THEN_DRAIN")
            code_details["PROBE_THEN_DRAIN"] = probe_detail

        baseline_detail = _category_baseline(txn, transactions, amount, current_key)
        if baseline_detail:
            codes.append("CATEGORY_BASELINE_EXCEEDED")
            code_details["CATEGORY_BASELINE_EXCEEDED"] = baseline_detail

        structuring_detail = _structuring(txn, transactions, amount)
        if structuring_detail:
            codes.append("STRUCTURING")
            code_details["STRUCTURING"] = structuring_detail

        recurring_reasons = _recurring_creep(txn, transactions, amount, current_key)
        if recurring_reasons:
            codes.append("RECURRING_CREEP")
            code_details["RECURRING_CREEP"] = "; ".join(recurring_reasons)

        if outlier_scores is None:
            mapping, method = _outlier_metadata(transactions)
        else:
            mapping, method = outlier_scores, outlier_method
        txn_key = (
            str(txn.get("id"))
            if txn.get("id") is not None
            else f"__index_{transactions.index(txn) if txn in transactions else -1}__"
        )
        outlier_info = mapping.get(txn_key) if mapping else None
        if outlier_info:
            outlier_score = float(outlier_info.get("score") or 0.0)
            resolved_outlier_method = str(outlier_info.get("method") or method or "")
            if outlier_info.get("outlier"):
                codes.append("STATISTICAL_OUTLIER")
                code_details["STATISTICAL_OUTLIER"] = (
                    f"{resolved_outlier_method} score {outlier_score:.4f}"
                )
        elif method:
            resolved_outlier_method = method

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
        generated_detail = code_details.get(code)
        entry: dict[str, Any] = {
            "code": code,
            "message": _FLAG_MESSAGES.get(code, _FLAG_MESSAGES.get("CUSTOM", "deterministic anomaly flag")),
        }
        if generated_detail or detail:
            entry["detail"] = generated_detail or detail
        if code == "STATISTICAL_OUTLIER" and outlier_score:
            entry["score"] = round(outlier_score, 4)
        details.append(entry)

    status = ",".join(tokens) if tokens else "NONE"
    code_set = set(flag_codes)
    risk_score = _risk_score(flag_codes, outlier_score)
    if code_set & _HIGH_RISK_FLAGS or risk_score >= 0.85:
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
        "score": risk_score,
        "risk_score": risk_score,
        "anomaly_score": risk_score,
        "outlier_score": round(outlier_score, 4),
        "outlier_method": resolved_outlier_method,
        "failed": failed,
        "is_debit": _is_debit(txn),
    }
