from __future__ import annotations

import copy

from app.reconciliation import MatchOptions, reconcile_transactions


def txn(
    txn_id: str,
    source: str,
    date: str,
    amount_paise: int,
    *,
    reference: str | None = None,
    merchant: str | None = None,
    description: str | None = None,
    source_index: int = 0,
) -> dict:
    return {
        "id": txn_id,
        "source": source,
        "date": date,
        "amount_paise": amount_paise,
        "reference": reference,
        "merchant": merchant,
        "description": description or merchant or reference or "transaction",
        "source_index": source_index,
        "status": "unmatched",
    }


def test_exact_utr_rrn_match_normalizes_reference_case_and_spaces():
    statement = [
        txn("s1", "statement", "2025-04-01", -125000, reference=" utr-123456789 "),
    ]
    ledger = [
        txn("l1", "ledger", "2025-04-01", -125000, reference="UTR123456789"),
    ]
    outcome = reconcile_transactions(statement, ledger)
    assert len(outcome.report["exact_matches"]) == 1
    match = outcome.report["exact_matches"][0]
    assert match["statement_transaction_id"] == "s1"
    assert match["ledger_transaction_id"] == "l1"
    assert match["tier"] == "exact"
    assert outcome.updates["s1"]["status"] == "matched_exact"
    assert outcome.updates["l1"]["status"] == "matched_exact"
    assert outcome.report["summary"]["exact_matches"] == 1


def test_reference_amount_mismatch_is_ambiguous_not_auto_matched():
    statement = [txn("s1", "statement", "2025-04-01", -125000, reference="UTR123")]
    ledger = [txn("l1", "ledger", "2025-04-01", -120000, reference="UTR123")]
    outcome = reconcile_transactions(statement, ledger)
    assert outcome.report["summary"]["exact_matches"] == 0
    assert outcome.report["summary"]["ambiguous"] == 1
    group = outcome.report["ambiguous"][0]
    assert group["reason"] == "reference_match_amount_mismatch"
    assert group["candidates"][0]["ledger_transaction_id"] == "l1"
    assert outcome.updates["s1"]["status"] == "ambiguous"


def test_fuzzy_amount_time_merchant_match():
    statement = [
        txn(
            "s1",
            "statement",
            "2025-04-01",
            -125000,
            merchant="Amazon Pay",
            description="UPI/1/AMAZON PAY",
        )
    ]
    ledger = [
        txn(
            "l1",
            "ledger",
            "2025-04-02",
            -125000,
            merchant="Amazon",
            description="Amazon order",
        )
    ]
    outcome = reconcile_transactions(statement, ledger)
    assert outcome.report["summary"]["fuzzy_matches"] == 1
    match = outcome.report["fuzzy_matches"][0]
    assert match["ledger_transaction_id"] == "l1"
    assert match["date_diff_days"] == 1
    assert match["merchant_similarity"] >= 0.72
    assert outcome.updates["s1"]["status"] == "matched_fuzzy"


def test_fuzzy_does_not_match_outside_date_window_or_opposite_direction():
    statement = [txn("s1", "statement", "2025-04-10", -50000, merchant="Swiggy")]
    ledger = [txn("l1", "ledger", "2025-04-01", -50000, merchant="Swiggy")]
    outcome = reconcile_transactions(
        statement, ledger, options=MatchOptions(date_tolerance_days=3)
    )
    assert outcome.report["summary"]["fuzzy_matches"] == 0
    assert outcome.report["summary"]["unmatched_statement"] == 1
    assert outcome.report["summary"]["unmatched_ledger"] == 1

    opposite = reconcile_transactions(
        [txn("s1", "statement", "2025-04-01", 50000, merchant="Swiggy")],
        [txn("l1", "ledger", "2025-04-01", -50000, merchant="Swiggy")],
    )
    assert opposite.report["summary"]["fuzzy_matches"] == 0


def test_multiple_fuzzy_candidates_become_ambiguous_and_require_manual_confirmation():
    statement = [
        txn("s1", "statement", "2025-04-01", -50000, merchant="Swiggy"),
    ]
    ledger = [
        txn("l1", "ledger", "2025-04-01", -50000, merchant="Swiggy", source_index=0),
        txn("l2", "ledger", "2025-04-02", -50000, merchant="Swiggy", source_index=1),
    ]
    outcome = reconcile_transactions(statement, ledger)
    assert outcome.report["summary"]["fuzzy_matches"] == 0
    assert outcome.report["summary"]["ambiguous"] == 1
    group = outcome.report["ambiguous"][0]
    assert len(group["candidates"]) == 2
    assert {c["ledger_transaction_id"] for c in group["candidates"]} == {"l1", "l2"}
    assert outcome.report["summary"]["unmatched_ledger"] == 0

    confirmed = reconcile_transactions(
        statement, ledger, confirmed_pairs=[("s1", "l1")]
    )
    assert confirmed.report["summary"]["manual_matches"] == 1
    assert confirmed.report["summary"]["ambiguous"] == 0
    assert confirmed.updates["s1"]["status"] == "matched_manual"
    assert confirmed.updates["l1"]["status"] == "matched_manual"
    assert confirmed.report["summary"]["unmatched_ledger"] == 1

    rejected = reconcile_transactions(
        statement, ledger, rejected_pairs={("s1", "l1")}
    )
    # l1 is excluded, leaving a single unambiguous candidate l2.
    assert rejected.report["summary"]["ambiguous"] == 0
    assert rejected.report["summary"]["fuzzy_matches"] == 1
    assert rejected.report["fuzzy_matches"][0]["ledger_transaction_id"] == "l2"


def test_duplicate_transactions_are_flagged_and_preserved():
    statement = [
        txn("s1", "statement", "2025-04-01", -125000, reference="UTR123", merchant="Amazon"),
        txn("s2", "statement", "2025-04-01", -125000, reference="UTR123", merchant="Amazon"),
    ]
    ledger = [
        txn("l1", "ledger", "2025-04-01", -125000, reference="UTR123", merchant="Amazon"),
    ]
    outcome = reconcile_transactions(statement, ledger)
    assert outcome.report["summary"]["exact_matches"] == 1
    assert outcome.report["summary"]["duplicates"] == 1
    duplicate = outcome.report["duplicates"][0]
    assert duplicate["duplicate_transaction_id"] == "s2"
    assert duplicate["canonical_transaction_id"] == "s1"
    assert outcome.updates["s2"]["status"] == "duplicate"
    assert outcome.updates["s2"]["duplicate_of"] == "s1"
    # Source records remain intact in lists / reports.
    assert len(statement) == 2
    assert len(ledger) == 1
    assert outcome.report["summary"]["statement_total"] == 2


def test_refund_reversal_links_to_original_without_deleting_records():
    statement = [
        txn("s1", "statement", "2025-04-01", -100000, reference="UTR111", merchant="Amazon"),
        txn(
            "s2",
            "statement",
            "2025-04-03",
            100000,
            reference="UTR222",
            merchant="Amazon",
            description="AMAZON REFUND",
            source_index=1,
        ),
    ]
    ledger = [
        txn("l1", "ledger", "2025-04-01", -100000, reference="UTR111", merchant="Amazon"),
    ]
    outcome = reconcile_transactions(statement, ledger)
    assert outcome.report["summary"]["exact_matches"] == 1
    assert outcome.report["summary"]["reversals"] == 1
    reversal = outcome.report["reversals"][0]
    assert reversal["reversal_transaction_id"] == "s2"
    assert reversal["original_transaction_id"] == "s1"
    assert reversal["date_diff_days"] == 2
    assert outcome.updates["s2"]["reversal_of"] == "s1"
    assert outcome.updates["s2"]["status"] == "reversal"
    assert outcome.report["summary"]["unmatched_statement"] == 0
    assert len(outcome.updates) == 3


def test_engine_does_not_mutate_source_records():
    statement = [txn("s1", "statement", "2025-04-01", -100000, merchant="Amazon")]
    ledger = [txn("l1", "ledger", "2025-04-01", -100000, merchant="Amazon")]
    snapshot = copy.deepcopy((statement, ledger))
    reconcile_transactions(statement, ledger)
    assert (statement, ledger) == snapshot


def test_unmatched_records_are_reported_when_no_candidates():
    statement = [txn("s1", "statement", "2025-04-01", -100000, merchant="Amazon")]
    ledger = [txn("l1", "ledger", "2025-04-01", -999999, merchant="Different")]
    outcome = reconcile_transactions(statement, ledger)
    assert outcome.report["summary"]["unmatched_statement"] == 1
    assert outcome.report["summary"]["unmatched_ledger"] == 1
    assert outcome.report["unmatched_statement"][0]["id"] == "s1"
    assert outcome.report["unmatched_ledger"][0]["id"] == "l1"
