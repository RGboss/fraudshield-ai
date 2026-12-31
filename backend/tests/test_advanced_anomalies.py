from __future__ import annotations

from app.analytics import summarize_analytics
from app.anomalies import analyze_transaction
from app.reconciliation import reconcile_transactions


def _txn(
    txn_id: str,
    date: str,
    amount_paise: int,
    *,
    direction: str = "debit",
    merchant: str | None = None,
    description: str | None = None,
    reference: str | None = None,
    category: str | None = None,
    source_index: int = 0,
    transaction_status: str = "SUCCESS",
) -> dict:
    signed = -abs(amount_paise) if direction == "debit" else abs(amount_paise)
    return {
        "id": txn_id,
        "date": date,
        "amount_paise": signed,
        "direction": direction,
        "merchant": merchant,
        "description": description or merchant or reference or txn_id,
        "reference": reference,
        "category": category,
        "source_index": source_index,
        "transaction_status": transaction_status,
        "anomaly_status": "NONE",
        "anomaly_flags": [],
    }


def test_first_time_payee_alert_for_unseen_debit_above_two_thousand():
    known_history = _txn(
        "known-1",
        "2025-04-01",
        50_000,
        merchant="Corner Store",
        source_index=0,
    )
    repeat = _txn(
        "known-2",
        "2025-04-02",
        210_000,
        merchant="Corner Store",
        source_index=1,
    )
    unseen = _txn(
        "new-1",
        "2025-04-03",
        250_000,
        merchant="Brand New Payee",
        source_index=2,
    )
    result = analyze_transaction(unseen, [known_history, repeat, unseen])
    assert "FIRST_TIME_PAYEE" in result["flags"]

    known_result = analyze_transaction(repeat, [known_history, repeat, unseen])
    assert "FIRST_TIME_PAYEE" not in known_result["flags"]

    small_unseen = _txn(
        "new-small",
        "2025-04-04",
        200_000,
        merchant="Another New Payee",
        source_index=3,
    )
    small_result = analyze_transaction(small_unseen, [known_history, repeat, unseen, small_unseen])
    assert "FIRST_TIME_PAYEE" not in small_result["flags"]


def test_first_time_payee_recognizes_upi_id_in_description():
    prior = _txn(
        "upi-prior",
        "2025-04-01",
        50_000,
        description="UPI/123456789012/alice@okbank/pay",
        source_index=0,
    )
    current = _txn(
        "upi-current",
        "2025-04-02",
        250_000,
        description="UPI/999999999999/alice@okbank/pay",
        source_index=1,
    )
    result = analyze_transaction(current, [prior, current])
    assert "FIRST_TIME_PAYEE" not in result["flags"]


def test_probe_then_drain_within_thirty_minutes_same_merchant():
    probe = _txn(
        "probe-1",
        "2025-04-01T10:00:00",
        500,
        merchant="Drain Merchant",
        source_index=0,
    )
    drain = _txn(
        "drain-1",
        "2025-04-01T10:20:00",
        150_000,
        merchant="Drain Merchant",
        source_index=1,
    )
    result = analyze_transaction(drain, [probe, drain])
    assert "PROBE_THEN_DRAIN" in result["flags"]
    detail = next(
        item for item in result["details"] if item["code"] == "PROBE_THEN_DRAIN"
    )
    assert "probe" in detail["detail"].lower()

    late = _txn(
        "drain-late",
        "2025-04-01T11:00:00",
        150_000,
        merchant="Drain Merchant",
        source_index=2,
    )
    late_result = analyze_transaction(late, [probe, drain, late])
    assert "PROBE_THEN_DRAIN" not in late_result["flags"]

    other_merchant = _txn(
        "drain-other",
        "2025-04-01T10:10:00",
        150_000,
        merchant="Different Merchant",
        source_index=3,
    )
    other_result = analyze_transaction(other_merchant, [probe, other_merchant])
    assert "PROBE_THEN_DRAIN" not in other_result["flags"]


def test_per_category_thirty_day_median_baseline_flags_three_x_spike():
    history = [
        _txn("food-1", "2025-04-01", 40_000, category="Food", source_index=0),
        _txn("food-2", "2025-04-05", 50_000, category="Food", source_index=1),
        _txn("food-3", "2025-04-08", 60_000, category="Food", source_index=2),
    ]
    spike = _txn(
        "food-spike",
        "2025-04-10",
        200_000,
        category="Food",
        source_index=3,
    )
    result = analyze_transaction(spike, [*history, spike])
    assert "CATEGORY_BASELINE_EXCEEDED" in result["flags"]
    detail = next(
        item
        for item in result["details"]
        if item["code"] == "CATEGORY_BASELINE_EXCEEDED"
    )
    assert "Food" in detail["detail"]
    assert "INR 500.00" in detail["detail"]

    normal = _txn("food-normal", "2025-04-10", 150_000, category="Food", source_index=4)
    normal_result = analyze_transaction(normal, [*history, normal])
    assert "CATEGORY_BASELINE_EXCEEDED" not in normal_result["flags"]

    old_history = [
        _txn("food-old", "2025-02-01", 40_000, category="Food", source_index=5),
    ]
    outside_window = _txn(
        "food-window", "2025-04-10", 500_000, category="Food", source_index=6
    )
    window_result = analyze_transaction(outside_window, [*old_history, outside_window])
    assert "CATEGORY_BASELINE_EXCEEDED" not in window_result["flags"]


def test_ghost_debit_statement_without_notification():
    statement = _txn(
        "stmt-1",
        "2025-04-01",
        125_000,
        merchant="Unnotified Merchant",
        reference="UTRGHOST001",
    )
    statement["source"] = "statement"
    outcome = reconcile_transactions([statement], [])
    assert outcome.report["summary"]["ghost_debits"] == 1
    ghost = outcome.report["ghost_debits"][0]
    assert ghost["statement_transaction_id"] == "stmt-1"
    assert ghost["reason"] == "statement_debit_without_notification"
    assert ghost["flag"] == "GHOST_DEBIT"
    assert "GHOST_DEBIT" in outcome.updates["stmt-1"]["anomaly_flags"]


def test_ghost_debit_failed_notification_that_settled():
    statement = _txn(
        "stmt-failed-notif",
        "2025-04-01",
        100_000,
        merchant="Settled Merchant",
        reference="UTRSETTLED1",
    )
    statement["source"] = "statement"
    failed_ledger = _txn(
        "ledger-failed-notif",
        "2025-04-01",
        100_000,
        merchant="Settled Merchant",
        reference="UTRSETTLED1",
        transaction_status="FAILED",
    )
    failed_ledger["source"] = "ledger"
    outcome = reconcile_transactions([statement], [failed_ledger])
    assert outcome.report["summary"]["exact_matches"] == 1
    assert outcome.report["summary"]["ghost_debits"] == 1
    ghost = outcome.report["ghost_debits"][0]
    assert ghost["reason"] == "failed_notification_settled"
    assert ghost["ledger_transaction_id"] == "ledger-failed-notif"
    assert "GHOST_DEBIT" in outcome.updates["stmt-failed-notif"]["anomaly_flags"]


def test_structuring_detects_multiple_debits_just_below_round_limit():
    first = _txn(
        "struct-1",
        "2025-04-01T09:00:00",
        999_900,
        merchant="Split Merchant A",
        source_index=0,
    )
    second = _txn(
        "struct-2",
        "2025-04-01T15:00:00",
        999_900,
        merchant="Split Merchant B",
        source_index=1,
    )
    result = analyze_transaction(second, [first, second])
    assert "STRUCTURING" in result["flags"]
    detail = next(item for item in result["details"] if item["code"] == "STRUCTURING")
    assert "INR 10,000" in detail["detail"]

    far_apart = _txn(
        "struct-3",
        "2025-04-03T15:00:00",
        999_900,
        merchant="Split Merchant C",
        source_index=2,
    )
    far_result = analyze_transaction(far_apart, [first, second, far_apart])
    assert "STRUCTURING" not in far_result["flags"]


def test_recurring_creep_amount_increase_and_outside_cycle():
    jan = _txn("rec-1", "2025-01-01", 50_000, merchant="Netflix", source_index=0)
    feb = _txn("rec-2", "2025-02-01", 50_000, merchant="Netflix", source_index=1)
    mar = _txn("rec-3", "2025-03-01", 50_000, merchant="Netflix", source_index=2)
    apr_creep = _txn("rec-4", "2025-04-01", 65_000, merchant="Netflix", source_index=3)
    creep_result = analyze_transaction(apr_creep, [jan, feb, mar, apr_creep])
    assert "RECURRING_CREEP" in creep_result["flags"]
    creep_detail = next(
        item for item in creep_result["details"] if item["code"] == "RECURRING_CREEP"
    )
    assert "amount rose" in creep_detail["detail"]

    apr_late = _txn("rec-late", "2025-04-20", 50_000, merchant="Netflix", source_index=4)
    cycle_result = analyze_transaction(apr_late, [jan, feb, mar, apr_late])
    assert "RECURRING_CREEP" in cycle_result["flags"]
    cycle_detail = next(
        item for item in cycle_result["details"] if item["code"] == "RECURRING_CREEP"
    )
    assert "usual cycle" in cycle_detail["detail"]


def test_statistical_outlier_scorer_flags_extreme_amount_with_twenty_transactions():
    transactions = []
    for index in range(19):
        transactions.append(
            _txn(
                f"normal-{index}",
                f"2025-03-{(index % 28) + 1:02d}",
                10_000 + (index % 3) * 500,
                merchant=f"Merchant {index}",
                source_index=index,
            )
        )
    extreme = _txn(
        "extreme-1",
        "2025-04-01",
        2_500_000,
        merchant="Extreme Merchant",
        source_index=19,
    )
    transactions.append(extreme)
    result = analyze_transaction(extreme, transactions)
    assert len(transactions) == 20
    assert "STATISTICAL_OUTLIER" in result["flags"]
    assert result["outlier_score"] > 0.5
    assert result["outlier_method"] in {"isolation_forest", "zscore_iqr"}
    assert result["anomaly_score"] > 0

    normal = analyze_transaction(transactions[0], transactions)
    assert "STATISTICAL_OUTLIER" not in normal["flags"]


def test_outlier_scorer_skips_small_transaction_sets():
    transactions = [
        _txn(
            f"small-{index}",
            "2025-04-01",
            10_000 + index * 100,
            merchant=f"Small {index}",
            source_index=index,
        )
        for index in range(19)
    ]
    result = analyze_transaction(transactions[-1], transactions)
    assert "STATISTICAL_OUTLIER" not in result["flags"]
    assert result["outlier_score"] == 0.0
    assert result["outlier_method"] is None


def test_analytics_includes_new_flags_and_scores():
    transactions = [
        _txn("probe-a", "2025-04-01T10:00:00", 500, merchant="Drain", source_index=0),
        _txn("drain-a", "2025-04-01T10:10:00", 150_000, merchant="Drain", source_index=1),
        _txn("split-a", "2025-04-02T09:00:00", 999_900, merchant="Split A", source_index=2),
        _txn("split-b", "2025-04-02T11:00:00", 999_900, merchant="Split B", source_index=3),
    ]
    summary = summarize_analytics(transactions)
    assert "PROBE_THEN_DRAIN" in summary["anomaly_counts"]
    assert "STRUCTURING" in summary["anomaly_counts"]
    assert summary["top_anomalies"]
    assert all("anomaly_score" in item for item in summary["top_anomalies"])
    assert summary["anomaly_score_max"] >= summary["anomaly_score_average"]
    assert "outlier_scoring_applied" in summary
