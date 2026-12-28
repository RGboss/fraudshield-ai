from __future__ import annotations

from typing import Any

from .privacy import redact_text

_CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    (
        "Food",
        (
            "swiggy",
            "zomato",
            "restaurant",
            "cafe",
            "coffee",
            "food",
            "dominos",
            "pizza",
            "grocery",
            "groceries",
            "blinkit",
            "zepto",
        ),
    ),
    (
        "Transport",
        (
            "uber",
            "ola",
            "metro",
            "fuel",
            "petrol",
            "diesel",
            "irctc",
            "railway",
            "flight",
            "airline",
            "parking",
            "fastag",
        ),
    ),
    (
        "Shopping",
        (
            "amazon",
            "flipkart",
            "myntra",
            "ajio",
            "shopping",
            "mall",
            "store",
            "retail",
            "meesho",
        ),
    ),
    (
        "Utilities",
        (
            "electricity",
            "water",
            "bill",
            "recharge",
            "broadband",
            "jio",
            "airtel",
            "vodafone",
            "gas",
            "utility",
        ),
    ),
    (
        "Entertainment",
        (
            "netflix",
            "spotify",
            "prime",
            "hotstar",
            "youtube",
            "bookmyshow",
            "cinema",
            "entertainment",
        ),
    ),
    (
        "Health",
        (
            "pharmacy",
            "hospital",
            "clinic",
            "medical",
            "apollo",
            "health",
            "doctor",
        ),
    ),
    (
        "Income",
        (
            "salary",
            "payroll",
            "interest",
            "dividend",
            "refund",
            "reversal",
            "cashback",
        ),
    ),
]


def derive_category(txn: dict[str, Any]) -> str:
    explicit = txn.get("category")
    if explicit is not None and str(explicit).strip():
        return redact_text(str(explicit).strip()).text

    haystack = " ".join(
        str(txn.get(field) or "") for field in ("merchant", "description")
    ).lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(keyword in haystack for keyword in keywords):
            return category

    direction = str(txn.get("direction") or "").strip().lower()
    amount = int(txn.get("amount_paise") or 0)
    if direction == "credit" or amount > 0:
        return "Income"
    return "Other"
