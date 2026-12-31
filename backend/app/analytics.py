from __future__ import annotations

from typing import Any, Iterable

from .anomalies import (
    analyze_transaction,
    compute_outlier_scores,
    is_failed_transaction,
)
from .categorize import derive_category


def _is_debit(txn: dict[str, Any]) -> bool:
    direction = str(txn.get("direction") or "").strip().lower()
    if direction in {"debit", "credit"}:
        return direction == "debit"
    return int(txn.get("amount_paise") or 0) < 0


def _merchant_name(txn: dict[str, Any]) -> str | None:
    merchant = txn.get("merchant")
    if merchant is not None and str(merchant).strip():
        return str(merchant).strip()
    return None


def summarize_analytics(
    transactions: Iterable[dict[str, Any]], *, top_limit: int = 5
) -> dict[str, Any]:
    all_transactions = list(transactions)
    included = [
        txn for txn in all_transactions if not is_failed_transaction(txn)
    ]
    failed_count = len(all_transactions) - len(included)

    total_spending_paise = 0
    total_credit_paise = 0
    total_debit_paise = 0
    category_totals: dict[str, int] = {}
    category_counts: dict[str, int] = {}
    merchant_totals: dict[str, int] = {}
    merchant_counts: dict[str, int] = {}
    anomaly_counts: dict[str, int] = {}
    anomaly_by_date: dict[str, dict[str, int]] = {}
    anomaly_transaction_count = 0
    anomaly_none_count = 0
    top_anomalies: list[dict[str, Any]] = []
    anomaly_scores: list[float] = []
    outlier_scores: list[float] = []
    outlier_map, outlier_method = compute_outlier_scores(all_transactions)

    for txn in included:
        raw_amount = int(txn.get("amount_paise") or 0)
        amount = abs(raw_amount)
        direction = "debit" if _is_debit(txn) else "credit"
        analysis = analyze_transaction(
            txn,
            all_transactions,
            outlier_scores=outlier_map,
            outlier_method=outlier_method,
        )
        anomaly_scores.append(float(analysis.get("anomaly_score") or 0.0))
        outlier_scores.append(float(analysis.get("outlier_score") or 0.0))

        if direction == "debit":
            total_spending_paise += abs(raw_amount)
            total_debit_paise += abs(raw_amount)
            category = derive_category(txn)
            category_totals[category] = category_totals.get(category, 0) + amount
            category_counts[category] = category_counts.get(category, 0) + 1
            merchant = _merchant_name(txn)
            if merchant:
                merchant_totals[merchant] = merchant_totals.get(merchant, 0) + amount
                merchant_counts[merchant] = merchant_counts.get(merchant, 0) + 1
        else:
            total_credit_paise += amount

        flags = analysis.get("flags") or []
        if flags:
            anomaly_transaction_count += 1
            top_anomalies.append(
                {
                    "transaction_id": txn.get("id"),
                    "date": txn.get("date"),
                    "merchant": _merchant_name(txn),
                    "description": txn.get("description"),
                    "amount_paise": amount,
                    "flags": list(flags),
                    "risk_level": analysis.get("risk_level"),
                    "anomaly_score": analysis.get("anomaly_score", 0.0),
                    "outlier_score": analysis.get("outlier_score", 0.0),
                    "outlier_method": analysis.get("outlier_method"),
                }
            )
        else:
            anomaly_none_count += 1
        date_key = str(txn.get("date") or "unknown")
        daily = anomaly_by_date.setdefault(date_key, {})
        for flag in flags:
            anomaly_counts[flag] = anomaly_counts.get(flag, 0) + 1
            daily[flag] = daily.get(flag, 0) + 1
        if flags:
            daily["_total"] = daily.get("_total", 0) + len(flags)
        else:
            daily.setdefault("_total", 0)

    sorted_categories = sorted(
        category_totals.items(), key=lambda item: (-item[1], item[0])
    )
    category_breakdown = {name: total for name, total in sorted_categories}
    category_breakdown_details = {
        name: {
            "category": name,
            "total_paise": total,
            "total_spending_paise": total,
            "count": category_counts.get(name, 0),
            "percentage": (
                round((total / total_spending_paise) * 100, 2)
                if total_spending_paise
                else 0.0
            ),
        }
        for name, total in sorted_categories
    }

    top_merchants = [
        {
            "merchant": merchant,
            "total_paise": total,
            "total_spending_paise": total,
            "count": merchant_counts.get(merchant, 0),
        }
        for merchant, total in sorted(
            merchant_totals.items(), key=lambda item: (-item[1], item[0])
        )[: max(0, top_limit)]
    ]

    anomaly_trend_by_date = [
        {
            "date": date,
            "count": counts.get("_total", 0),
            "flags": {key: value for key, value in counts.items() if key != "_total"},
        }
        for date, counts in sorted(anomaly_by_date.items())
    ]

    sorted_anomalies = dict(
        sorted(anomaly_counts.items(), key=lambda item: (-item[1], item[0]))
    )
    top_anomalies.sort(
        key=lambda item: (
            -float(item.get("anomaly_score") or 0.0),
            str(item.get("date") or ""),
            str(item.get("transaction_id") or ""),
        )
    )
    anomaly_score_max = max(anomaly_scores) if anomaly_scores else 0.0
    anomaly_score_average = (
        round(sum(anomaly_scores) / len(anomaly_scores), 4)
        if anomaly_scores
        else 0.0
    )
    outlier_score_max = max(outlier_scores) if outlier_scores else 0.0

    return {
        "currency": "INR",
        "transaction_count": len(all_transactions),
        "included_transaction_count": len(included),
        "excluded_transaction_count": failed_count,
        "failed_transaction_count": failed_count,
        "total_spending_paise": total_spending_paise,
        "total_spending": total_spending_paise,
        "total_spent_paise": total_spending_paise,
        "total_spending_rupees": round(total_spending_paise / 100, 2),
        "total_debit_paise": total_debit_paise,
        "total_credit_paise": total_credit_paise,
        "category_breakdown": category_breakdown,
        "category_breakdown_details": category_breakdown_details,
        "categories": category_breakdown,
        "anomaly_trend_counts": sorted_anomalies,
        "anomaly_trends": sorted_anomalies,
        "anomaly_counts": sorted_anomalies,
        "anomaly_trend_by_date": anomaly_trend_by_date,
        "anomaly_transaction_count": anomaly_transaction_count,
        "anomaly_none_count": anomaly_none_count,
        "anomaly_score_max": round(anomaly_score_max, 4),
        "anomaly_score_average": anomaly_score_average,
        "outlier_score_max": round(outlier_score_max, 4),
        "outlier_scoring_applied": bool(outlier_map),
        "outlier_method": outlier_method,
        "top_anomalies": top_anomalies[:10],
        "top_merchants": top_merchants,
    }
