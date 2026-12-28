from __future__ import annotations

import json
import os
from typing import Any

import httpx

from .categorize import derive_category
from .privacy import redact_mapping, redact_text

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def build_ai_context(
    txn: dict[str, Any], analysis: dict[str, Any]
) -> dict[str, Any]:
    """Build the minimal, allow-listed context sent to Gemini.

    Raw references, account details, source fields and user identifiers are
    intentionally excluded. Every included string is additionally redacted
    fail-closed.
    """
    amount = abs(int(txn.get("amount_paise") or 0))
    direction = str(txn.get("direction") or "").strip().lower()
    if direction not in {"debit", "credit"}:
        direction = "debit" if int(txn.get("amount_paise") or 0) < 0 else "credit"

    merchant = txn.get("merchant")
    description = txn.get("description")

    context = {
        "anomaly_status": analysis.get("status", "NONE"),
        "anomaly_flags": list(analysis.get("flags") or []),
        "anomaly_flag_details": [
            {
                "code": detail.get("code"),
                **({"detail": detail.get("detail")} if detail.get("detail") else {}),
            }
            for detail in analysis.get("details") or []
        ],
        "risk_level": analysis.get("risk_level", "low"),
        "metadata": {
            "transaction_id": redact_text(str(txn.get("id") or "")).text,
            "date": redact_text(str(txn.get("date") or "")).text,
            "amount_paise": amount,
            "direction": direction,
            "category": redact_text(derive_category(txn)).text,
            "merchant": (
                redact_text(str(merchant)).text if merchant not in (None, "") else None
            ),
            "description": (
                redact_text(str(description)).text
                if description not in (None, "")
                else ""
            ),
        },
    }
    cleaned, _ = redact_mapping(context)
    return cleaned


def build_prompt(context: dict[str, Any]) -> str:
    serialized = json.dumps(context, sort_keys=True, separators=(",", ":"))
    return (
        "You are a financial risk explanation assistant. Explain the deterministic "
        "anomaly flags for this transaction in concise plain language. The "
        "deterministic anomaly status is authoritative and must never be changed, "
        "overridden, or downgraded. Use only the sanitized context below; do not "
        "invent personal data. Return a short explanation only.\n\n"
        f"Sanitized context: {serialized}"
    )


def request_gemini_explanation(
    context: dict[str, Any],
    *,
    api_key: str | None = None,
    model: str | None = None,
) -> str | None:
    key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY")
    if key is None or not str(key).strip():
        return None

    model_name = (model or os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    url = (
        f"{GEMINI_API_BASE}/{model_name}:generateContent"
        f"?key={str(key).strip()}"
    )
    payload = {
        "contents": [{"parts": [{"text": build_prompt(context)}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 256,
        },
    }
    try:
        response = httpx.post(
            url,
            headers={"Content-Type": "application/json"},
            json=payload,
            timeout=10.0,
        )
        response.raise_for_status()
        data = response.json()
        candidates = data.get("candidates") if isinstance(data, dict) else None
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts", [])
        texts = [
            str(part.get("text"))
            for part in parts
            if isinstance(part, dict) and part.get("text")
        ]
        explanation = " ".join(text.strip() for text in texts if text.strip())
        return explanation or None
    except Exception:
        return None


def deterministic_template_explanation(
    analysis: dict[str, Any], txn: dict[str, Any] | None = None
) -> str:
    flags = list(analysis.get("flags") or [])
    status = analysis.get("status") or "NONE"
    if not flags:
        if analysis.get("failed"):
            return (
                "Deterministic anomaly status is NONE. This transaction is marked "
                "as failed and is excluded from spending analytics."
            )
        return (
            "Deterministic anomaly status is NONE. No large-amount, rapid-repeat, "
            "round-amount, or high-velocity anomaly flags were detected for this "
            "transaction."
        )

    descriptions = []
    details_by_code = {
        str(detail.get("code")): detail for detail in analysis.get("details") or []
    }
    for flag in flags:
        detail = details_by_code.get(flag, {})
        message = detail.get("message") or {
            "LARGE_AMOUNT": "amount exceeds the large-amount threshold",
            "RAPID_REPEAT": "merchant is repeated three or more times",
            "ROUND_AMOUNT": "amount is a large round figure",
            "HIGH_VELOCITY": "total transaction velocity is high",
        }.get(flag, "a deterministic anomaly flag was raised")
        descriptions.append(f"{flag}: {message}")

    amount = abs(int((txn or {}).get("amount_paise") or 0))
    amount_text = f" The transaction amount is INR {amount / 100:.2f}." if amount else ""
    return (
        f"Deterministic anomaly status is {status}: " + "; ".join(descriptions) + "."
        f"{amount_text} The deterministic status is authoritative and is not changed "
        "by AI explanations."
    )
