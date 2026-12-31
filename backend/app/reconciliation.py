from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
from typing import Any

from .anomalies import is_failed_transaction, parse_anomaly_tokens
from .parsing.common import normalize_merchant, normalize_reference
from .parsing.normalize import parse_date

_REFUND_KEYWORDS = (
    "refund",
    "reversal",
    "reversed",
    "chargeback",
    "returned",
    "return",
    "reversal",
    "credit reversal",
    "refunded",
)


@dataclass(frozen=True)
class MatchOptions:
    date_tolerance_days: int = 3
    amount_tolerance_paise: int = 100
    merchant_threshold: float = 0.72
    reversal_window_days: int = 30
    ambiguity_merchant_floor: float = 0.35


@dataclass
class ReconcileOutcome:
    report: dict[str, Any]
    updates: dict[str, dict[str, Any]] = field(default_factory=dict)


def _txn_date(txn: dict[str, Any]) -> date:
    return parse_date(txn["date"])


def _is_debit(txn: dict[str, Any]) -> bool:
    direction = str(txn.get("direction") or "").strip().lower()
    if direction:
        return direction == "debit"
    return int(txn.get("amount_paise") or 0) < 0


def _mark_ghost_flag(
    updates: dict[str, dict[str, Any]], txn: dict[str, Any]
) -> None:
    existing = parse_anomaly_tokens(txn.get("anomaly_status"))
    if txn.get("anomaly_flags"):
        for token in parse_anomaly_tokens(txn.get("anomaly_flags")):
            if token not in existing:
                existing.append(token)
    if "GHOST_DEBIT" not in {token.split(":", 1)[0].upper() for token in existing}:
        existing.append("GHOST_DEBIT")
    update = updates.setdefault(txn["id"], {})
    update["anomaly_flags"] = existing
    update["anomaly_status"] = ",".join(existing) if existing else "NONE"


def _has_refund_keyword(txn: dict[str, Any]) -> bool:
    haystack = " ".join(
        str(txn.get(key) or "")
        for key in ("description", "merchant", "reference")
    ).lower()
    return any(keyword in haystack for keyword in _REFUND_KEYWORDS)


def merchant_similarity(left: Any, right: Any) -> float:
    a = normalize_merchant(left)
    b = normalize_merchant(right)
    if not a and not b:
        return 0.0
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = SequenceMatcher(None, a, b).ratio()
    tokens_a = set(a.split())
    tokens_b = set(b.split())
    overlap = 0.0
    if tokens_a and tokens_b:
        intersection = tokens_a & tokens_b
        if intersection:
            overlap = len(intersection) / min(len(tokens_a), len(tokens_b))
            if tokens_a <= tokens_b or tokens_b <= tokens_a:
                overlap = 1.0
    # Also compare description text if merchant strings are sparse.
    return max(ratio, overlap)


def _txn_merchant_text(txn: dict[str, Any]) -> str:
    merchant = txn.get("merchant")
    if merchant:
        return str(merchant)
    return str(txn.get("description") or "")


def _public_match(
    statement: dict[str, Any],
    ledger: dict[str, Any],
    *,
    tier: str,
    reason: str,
    score: float = 1.0,
    date_diff_days: int = 0,
    similarity: float = 1.0,
) -> dict[str, Any]:
    return {
        "tier": tier,
        "reason": reason,
        "statement_transaction_id": statement["id"],
        "bank_transaction_id": statement["id"],
        "ledger_transaction_id": ledger["id"],
        "internal_transaction_id": ledger["id"],
        "statement_date": statement["date"],
        "ledger_date": ledger["date"],
        "amount_paise": statement["amount_paise"],
        "ledger_amount_paise": ledger["amount_paise"],
        "reference": statement.get("reference") or ledger.get("reference"),
        "merchant": statement.get("merchant") or ledger.get("merchant"),
        "date_diff_days": date_diff_days,
        "merchant_similarity": round(similarity, 4),
        "score": round(score, 4),
    }


def _candidate_entry(
    statement: dict[str, Any],
    ledger: dict[str, Any],
    *,
    score: float,
    date_diff_days: int,
    similarity: float,
    reason: str,
) -> dict[str, Any]:
    return {
        "ledger_transaction_id": ledger["id"],
        "internal_transaction_id": ledger["id"],
        "ledger_date": ledger["date"],
        "amount_paise": ledger["amount_paise"],
        "reference": ledger.get("reference"),
        "merchant": ledger.get("merchant"),
        "date_diff_days": date_diff_days,
        "merchant_similarity": round(similarity, 4),
        "score": round(score, 4),
        "reason": reason,
    }


def _detect_duplicates(
    transactions: list[dict[str, Any]],
    *,
    protected_ids: set[str],
) -> tuple[dict[str, tuple[str, str]], list[dict[str, Any]]]:
    duplicate_map: dict[str, tuple[str, str]] = {}
    report: list[dict[str, Any]] = []
    by_ref: dict[tuple[str, int], str] = {}
    by_fingerprint: dict[tuple[str, int, str], str] = {}

    ordered = sorted(
        transactions,
        key=lambda t: (
            str(t.get("date") or ""),
            int(t.get("source_index") or 0),
            str(t["id"]),
        ),
    )
    for txn in ordered:
        txn_id = txn["id"]
        if txn_id in protected_ids:
            continue
        source = txn.get("source")
        ref = normalize_reference(txn.get("reference"))
        merchant_key = normalize_merchant(
            txn.get("merchant") or txn.get("description")
        )
        ref_key = (ref or "", int(txn["amount_paise"]))
        fingerprint = (
            str(txn.get("date")),
            int(txn["amount_paise"]),
            merchant_key,
        )

        canonical_id: str | None = None
        reason = ""
        if ref and ref_key in by_ref:
            canonical_id = by_ref[ref_key]
            reason = "duplicate_reference_and_amount"
        elif merchant_key and fingerprint in by_fingerprint:
            canonical_id = by_fingerprint[fingerprint]
            reason = "duplicate_date_amount_merchant"

        if canonical_id is not None:
            duplicate_map[txn_id] = (canonical_id, reason)
            report.append(
                {
                    "duplicate_transaction_id": txn_id,
                    "canonical_transaction_id": canonical_id,
                    "source": source,
                    "reason": reason,
                    "date": txn.get("date"),
                    "amount_paise": txn.get("amount_paise"),
                    "reference": txn.get("reference"),
                    "merchant": txn.get("merchant"),
                }
            )
            continue

        if ref:
            by_ref[ref_key] = txn_id
        if merchant_key:
            by_fingerprint[fingerprint] = txn_id
    return duplicate_map, report


def _detect_reversals(
    transactions: list[dict[str, Any]],
    *,
    excluded_ids: set[str],
    window_days: int,
    merchant_threshold: float,
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    reversal_map: dict[str, str] = {}
    report: list[dict[str, Any]] = []
    eligible = [
        txn
        for txn in transactions
        if txn["id"] not in excluded_ids
    ]
    eligible.sort(key=lambda t: (_txn_date(t), int(t.get("source_index") or 0), str(t["id"])))
    used_as_reversal: set[str] = set()

    for idx, later in enumerate(eligible):
        if later["id"] in used_as_reversal:
            continue
        later_date = _txn_date(later)
        later_amount = int(later["amount_paise"])
        later_keyword = _has_refund_keyword(later)
        later_ref = normalize_reference(later.get("reference"))
        best: tuple[float, dict[str, Any], int, str] | None = None

        for earlier in eligible[:idx]:
            if earlier["id"] in used_as_reversal:
                continue
            earlier_amount = int(earlier["amount_paise"])
            if earlier_amount == 0 or later_amount == 0:
                continue
            if (earlier_amount > 0) == (later_amount > 0):
                continue
            if abs(earlier_amount) != abs(later_amount):
                continue
            earlier_date = _txn_date(earlier)
            if later_date < earlier_date:
                continue
            diff_days = (later_date - earlier_date).days
            if diff_days > window_days:
                continue
            earlier_ref = normalize_reference(earlier.get("reference"))
            same_ref = bool(later_ref and earlier_ref and later_ref == earlier_ref)
            sim = merchant_similarity(
                _txn_merchant_text(earlier), _txn_merchant_text(later)
            )
            keyword_ok = later_keyword
            strong = (
                keyword_ok
                or same_ref
                or sim >= max(merchant_threshold, 0.7)
            )
            # Require some topical link even when refund keyword is present.
            linked = (
                keyword_ok
                and (
                    sim >= merchant_threshold * 0.7
                    or same_ref
                    or not (later.get("merchant") and earlier.get("merchant"))
                )
            ) or same_ref or sim >= max(merchant_threshold, 0.7)
            if not strong or not linked:
                continue
            score = (
                (1.0 if same_ref else 0.0)
                + sim
                + (0.5 if keyword_ok else 0.0)
                + (0.5 if earlier.get("source") == later.get("source") else 0.0)
            )
            if best is None or score > best[0] or (
                score == best[0] and diff_days < best[2]
            ):
                reason = (
                    "refund_reversal_keyword"
                    if keyword_ok
                    else "reversal_reference_match"
                    if same_ref
                    else "reversal_merchant_amount_match"
                )
                best = (score, earlier, diff_days, reason)

        if best is not None:
            _, earlier, diff_days, reason = best
            reversal_map[later["id"]] = earlier["id"]
            used_as_reversal.add(later["id"])
            report.append(
                {
                    "reversal_transaction_id": later["id"],
                    "original_transaction_id": earlier["id"],
                    "source": later.get("source"),
                    "amount_paise": later_amount,
                    "original_amount_paise": earlier["amount_paise"],
                    "date": later.get("date"),
                    "original_date": earlier.get("date"),
                    "date_diff_days": diff_days,
                    "reason": reason,
                    "merchant": later.get("merchant") or earlier.get("merchant"),
                }
            )
    return reversal_map, report


def reconcile_transactions(
    statement_transactions: list[dict[str, Any]],
    ledger_transactions: list[dict[str, Any]],
    *,
    confirmed_pairs: list[tuple[str, str]] | None = None,
    rejected_pairs: set[tuple[str, str]] | None = None,
    rejected_statement_ids: set[str] | None = None,
    options: MatchOptions | None = None,
    user_id: str = "default",
) -> ReconcileOutcome:
    """Run the 3-tier reconciliation engine without mutating source records."""
    options = options or MatchOptions()
    confirmed_pairs = list(confirmed_pairs or [])
    rejected_pairs = set(rejected_pairs or set())
    rejected_statement_ids = set(rejected_statement_ids or set())

    statements = [dict(t) for t in statement_transactions if t.get("source") == "statement"]
    ledgers = [dict(t) for t in ledger_transactions if t.get("source") == "ledger"]
    all_by_id = {t["id"]: t for t in statements + ledgers}

    updates: dict[str, dict[str, Any]] = {}
    for txn in statements + ledgers:
        updates[txn["id"]] = {
            "status": "unmatched",
            "match_type": None,
            "matched_transaction_id": None,
            "match_score": None,
            "duplicate_of": None,
            "reversal_of": None,
            "ambiguous_count": 0,
        }

    # Validate confirmed pairs (one statement + one ledger, both present).
    valid_confirmed: list[tuple[str, str]] = []
    reserved_ids: set[str] = set()
    manual_matches: list[dict[str, Any]] = []
    for left_id, right_id in confirmed_pairs:
        left = all_by_id.get(left_id)
        right = all_by_id.get(right_id)
        if not left or not right:
            continue
        if left.get("source") == right.get("source"):
            continue
        if left.get("source") == "ledger":
            left, right = right, left
        if left["id"] in reserved_ids or right["id"] in reserved_ids:
            continue
        valid_confirmed.append((left["id"], right["id"]))
        reserved_ids.update({left["id"], right["id"]})
        match = _public_match(
            left, right, tier="manual", reason="manual_confirmation"
        )
        manual_matches.append(match)
        updates[left["id"]].update(
            {
                "status": "matched_manual",
                "match_type": "manual_confirmation",
                "matched_transaction_id": right["id"],
                "match_score": 1.0,
            }
        )
        updates[right["id"]].update(
            {
                "status": "matched_manual",
                "match_type": "manual_confirmation",
                "matched_transaction_id": left["id"],
                "match_score": 1.0,
            }
        )

    duplicates: list[dict[str, Any]] = []
    duplicate_map: dict[str, tuple[str, str]] = {}
    for source_list in (statements, ledgers):
        source_dupes, source_report = _detect_duplicates(
            source_list, protected_ids=reserved_ids
        )
        duplicate_map.update(source_dupes)
        duplicates.extend(source_report)
    for txn_id, (canonical_id, reason) in duplicate_map.items():
        updates[txn_id].update(
            {"status": "duplicate", "duplicate_of": canonical_id, "reason": reason}
        )

    duplicate_ids = set(duplicate_map)
    reversal_map, reversals = _detect_reversals(
        statements + ledgers,
        excluded_ids=reserved_ids | duplicate_ids,
        window_days=options.reversal_window_days,
        merchant_threshold=options.merchant_threshold,
    )
    for txn_id, original_id in reversal_map.items():
        updates[txn_id]["reversal_of"] = original_id

    matched_statement_ids: set[str] = set(reserved_ids)
    matched_ledger_ids: set[str] = set(reserved_ids)
    # Reserved ids could belong to either side; track separately.
    matched_statement_ids = {
        t["id"] for t in statements if t["id"] in reserved_ids
    }
    matched_ledger_ids = {t["id"] for t in ledgers if t["id"] in reserved_ids}

    excluded_statement_ids = duplicate_ids | rejected_statement_ids

    exact_matches: list[dict[str, Any]] = []
    ambiguous_groups: dict[str, dict[str, Any]] = {}
    ambiguous_statement_ids: set[str] = set()
    ambiguous_candidate_ledger_ids: set[str] = set()

    ordered_statements = sorted(
        [t for t in statements if t["id"] not in reserved_ids and t["id"] not in duplicate_ids],
        key=lambda t: (_txn_date(t), int(t.get("source_index") or 0), str(t["id"])),
    )
    ordered_ledgers = sorted(
        [t for t in ledgers if t["id"] not in reserved_ids and t["id"] not in duplicate_ids],
        key=lambda t: (_txn_date(t), int(t.get("source_index") or 0), str(t["id"])),
    )
    ledger_by_ref: dict[str, list[dict[str, Any]]] = {}
    for ledger in ordered_ledgers:
        ref = normalize_reference(ledger.get("reference"))
        if ref:
            ledger_by_ref.setdefault(ref, []).append(ledger)

    # Tier 1: exact UTR/RRN/RRN match.
    for statement in ordered_statements:
        if statement["id"] in excluded_statement_ids:
            continue
        if statement["id"] in matched_statement_ids:
            continue
        ref = normalize_reference(statement.get("reference"))
        if not ref:
            continue
        candidates = [
            ledger
            for ledger in ledger_by_ref.get(ref, [])
            if ledger["id"] not in matched_ledger_ids
            and (statement["id"], ledger["id"]) not in rejected_pairs
        ]
        if not candidates:
            continue
        exact = [
            ledger
            for ledger in candidates
            if int(ledger["amount_paise"]) == int(statement["amount_paise"])
        ]
        if len(exact) == 1:
            ledger = exact[0]
            match = _public_match(
                statement,
                ledger,
                tier="exact",
                reason="exact_reference_amount_match",
                score=1.0,
                date_diff_days=abs(
                    (_txn_date(statement) - _txn_date(ledger)).days
                ),
                similarity=merchant_similarity(
                    _txn_merchant_text(statement), _txn_merchant_text(ledger)
                ),
            )
            exact_matches.append(match)
            matched_statement_ids.add(statement["id"])
            matched_ledger_ids.add(ledger["id"])
            updates[statement["id"]].update(
                {
                    "status": "matched_exact",
                    "match_type": "exact_utr_rrn",
                    "matched_transaction_id": ledger["id"],
                    "match_score": 1.0,
                }
            )
            updates[ledger["id"]].update(
                {
                    "status": "matched_exact",
                    "match_type": "exact_utr_rrn",
                    "matched_transaction_id": statement["id"],
                    "match_score": 1.0,
                }
            )
            continue

        reason = (
            "multiple_reference_matches"
            if len(exact) > 1 or len(candidates) > 1
            else "reference_match_amount_mismatch"
        )
        candidate_pool = exact if len(exact) > 1 else candidates
        entries = [
            _candidate_entry(
                statement,
                ledger,
                score=1.0 if int(ledger["amount_paise"]) == int(statement["amount_paise"]) else 0.5,
                date_diff_days=abs((_txn_date(statement) - _txn_date(ledger)).days),
                similarity=merchant_similarity(
                    _txn_merchant_text(statement), _txn_merchant_text(ledger)
                ),
                reason=reason,
            )
            for ledger in candidate_pool
        ]
        ambiguous_groups[statement["id"]] = {
            "statement_transaction_id": statement["id"],
            "bank_transaction_id": statement["id"],
            "statement_date": statement["date"],
            "statement_amount_paise": statement["amount_paise"],
            "statement_merchant": statement.get("merchant"),
            "statement_reference": statement.get("reference"),
            "reason": reason,
            "candidates": entries,
        }
        ambiguous_statement_ids.add(statement["id"])
        ambiguous_candidate_ledger_ids.update(entry["ledger_transaction_id"] for entry in entries)

    # Tier 2: fuzzy amount + time + merchant matching.
    available_statements = [
        t
        for t in ordered_statements
        if t["id"] not in matched_statement_ids
        and t["id"] not in excluded_statement_ids
        and t["id"] not in ambiguous_statement_ids
    ]
    available_ledgers = [
        t for t in ordered_ledgers if t["id"] not in matched_ledger_ids
    ]
    ledger_lookup = {t["id"]: t for t in available_ledgers}

    def edge_metrics(
        statement: dict[str, Any], ledger: dict[str, Any]
    ) -> tuple[int, int, float, float] | None:
        s_amount = int(statement["amount_paise"])
        l_amount = int(ledger["amount_paise"])
        if (s_amount > 0) != (l_amount > 0):
            return None
        amount_diff = abs(abs(s_amount) - abs(l_amount))
        if amount_diff > options.amount_tolerance_paise:
            return None
        s_date = _txn_date(statement)
        l_date = _txn_date(ledger)
        date_diff = abs((s_date - l_date).days)
        if date_diff > options.date_tolerance_days:
            return None
        similarity = merchant_similarity(
            _txn_merchant_text(statement), _txn_merchant_text(ledger)
        )
        amount_score = (
            1.0
            if amount_diff == 0
            else max(
                0.0,
                1.0 - amount_diff / max(1, options.amount_tolerance_paise + 1),
            )
        )
        date_score = (
            1.0
            if date_diff == 0
            else max(0.0, 1.0 - date_diff / max(1, options.date_tolerance_days + 1))
        )
        score = round(0.45 * amount_score + 0.2 * date_score + 0.35 * similarity, 4)
        return amount_diff, date_diff, similarity, score

    fuzzy_matches: list[dict[str, Any]] = []

    while True:
        qualified_edges: dict[str, list[tuple[str, int, int, float, float]]] = {}
        ledger_degrees: dict[str, int] = {}
        for statement in available_statements:
            if statement["id"] in matched_statement_ids:
                continue
            edges = []
            for ledger in available_ledgers:
                if ledger["id"] in matched_ledger_ids:
                    continue
                if (statement["id"], ledger["id"]) in rejected_pairs:
                    continue
                metrics = edge_metrics(statement, ledger)
                if metrics is None:
                    continue
                _, date_diff, similarity, score = metrics
                if similarity >= options.merchant_threshold:
                    edges.append((ledger["id"], metrics[0], date_diff, similarity, score))
            if edges:
                qualified_edges[statement["id"]] = edges
                for ledger_id, *_ in edges:
                    ledger_degrees[ledger_id] = ledger_degrees.get(ledger_id, 0) + 1

        mutual_pairs: list[tuple[str, str, int, int, float, float]] = []
        for statement_id, edges in qualified_edges.items():
            if len(edges) != 1:
                continue
            ledger_id, amount_diff, date_diff, similarity, score = edges[0]
            if ledger_degrees.get(ledger_id, 0) == 1:
                mutual_pairs.append(
                    (statement_id, ledger_id, amount_diff, date_diff, similarity, score)
                )
        if not mutual_pairs:
            break
        for statement_id, ledger_id, amount_diff, date_diff, similarity, score in mutual_pairs:
            if statement_id in matched_statement_ids or ledger_id in matched_ledger_ids:
                continue
            statement = all_by_id[statement_id]
            ledger = all_by_id[ledger_id]
            match = _public_match(
                statement,
                ledger,
                tier="fuzzy",
                reason="fuzzy_amount_time_merchant_match",
                score=score,
                date_diff_days=date_diff,
                similarity=similarity,
            )
            match["amount_diff_paise"] = amount_diff
            fuzzy_matches.append(match)
            matched_statement_ids.add(statement_id)
            matched_ledger_ids.add(ledger_id)
            updates[statement_id].update(
                {
                    "status": "matched_fuzzy",
                    "match_type": "fuzzy_amount_time_merchant",
                    "matched_transaction_id": ledger_id,
                    "match_score": score,
                }
            )
            updates[ledger_id].update(
                {
                    "status": "matched_fuzzy",
                    "match_type": "fuzzy_amount_time_merchant",
                    "matched_transaction_id": statement_id,
                    "match_score": score,
                }
            )

    # Remaining available statements: classify as ambiguous or unmatched.
    for statement in available_statements:
        if statement["id"] in matched_statement_ids:
            continue
        if statement["id"] in ambiguous_statement_ids:
            continue
        if statement["id"] in excluded_statement_ids:
            continue
        qualified = []
        weak = []
        for ledger in available_ledgers:
            if ledger["id"] in matched_ledger_ids:
                continue
            if (statement["id"], ledger["id"]) in rejected_pairs:
                continue
            metrics = edge_metrics(statement, ledger)
            if metrics is None:
                continue
            amount_diff, date_diff, similarity, score = metrics
            if similarity >= options.merchant_threshold:
                qualified.append((ledger, metrics))
            elif similarity >= options.ambiguity_merchant_floor:
                weak.append((ledger, metrics))
        candidates = qualified if qualified else weak
        if not candidates:
            continue
        reason = (
            "multiple_fuzzy_candidates"
            if len(candidates) > 1
            else "weak_single_candidate_requires_confirmation"
            if not qualified
            else "shared_fuzzy_candidate"
        )
        entries = [
            _candidate_entry(
                statement,
                ledger,
                score=metrics[3],
                date_diff_days=metrics[1],
                similarity=metrics[2],
                reason=reason,
            )
            for ledger, metrics in candidates
        ]
        ambiguous_groups[statement["id"]] = {
            "statement_transaction_id": statement["id"],
            "bank_transaction_id": statement["id"],
            "statement_date": statement["date"],
            "statement_amount_paise": statement["amount_paise"],
            "statement_merchant": statement.get("merchant"),
            "statement_reference": statement.get("reference"),
            "reason": reason,
            "candidates": entries,
        }
        ambiguous_statement_ids.add(statement["id"])
        ambiguous_candidate_ledger_ids.update(entry["ledger_transaction_id"] for entry in entries)

    for statement_id, group in ambiguous_groups.items():
        updates[statement_id].update(
            {
                "status": "ambiguous",
                "ambiguous_count": len(group["candidates"]),
                "reason": group["reason"],
            }
        )

    # Reversal status for unmatched reversal records.
    for txn_id, original_id in reversal_map.items():
        if updates[txn_id]["status"] == "unmatched":
            updates[txn_id]["status"] = "reversal"

    unmatched_statements: list[dict[str, Any]] = []
    unmatched_ledgers: list[dict[str, Any]] = []
    for statement in statements:
        txn_id = statement["id"]
        if txn_id in duplicate_ids or txn_id in ambiguous_statement_ids:
            continue
        if txn_id in matched_statement_ids:
            continue
        if reversal_map.get(txn_id):
            continue
        if txn_id in rejected_statement_ids:
            # Explicitly rejected statements remain source records, listed as unmatched.
            unmatched_statements.append(_public_transaction(statement, updates[txn_id]))
            continue
        unmatched_statements.append(_public_transaction(statement, updates[txn_id]))

    for ledger in ledgers:
        txn_id = ledger["id"]
        if txn_id in duplicate_ids or txn_id in matched_ledger_ids:
            continue
        if txn_id in ambiguous_candidate_ledger_ids:
            continue
        if reversal_map.get(txn_id):
            continue
        unmatched_ledgers.append(_public_transaction(ledger, updates[txn_id]))

    ambiguous_list = list(ambiguous_groups.values())

    ghost_debits: list[dict[str, Any]] = []
    ghost_keys: set[tuple[str, str | None, str]] = set()

    def _add_ghost(
        statement: dict[str, Any],
        ledger_id: str | None,
        reason: str,
    ) -> None:
        key = (statement["id"], ledger_id, reason)
        if key in ghost_keys:
            return
        ghost_keys.add(key)
        ghost_debits.append(
            {
                "transaction_id": statement["id"],
                "statement_transaction_id": statement["id"],
                "ledger_transaction_id": ledger_id,
                "source": statement.get("source"),
                "reason": reason,
                "flag": "GHOST_DEBIT",
                "date": statement.get("date"),
                "amount_paise": statement.get("amount_paise"),
                "merchant": statement.get("merchant"),
                "reference": statement.get("reference"),
            }
        )
        _mark_ghost_flag(updates, statement)
        if ledger_id and ledger_id in all_by_id:
            _mark_ghost_flag(updates, all_by_id[ledger_id])

    for statement in statements:
        if not _is_debit(statement):
            continue
        if is_failed_transaction(statement):
            continue
        statement_id = statement["id"]
        if statement_id in duplicate_ids or statement_id in matched_statement_ids:
            continue
        if statement_id in ambiguous_statement_ids or statement_id in reversal_map:
            continue
        _add_ghost(statement, None, "statement_debit_without_notification")

    for match in exact_matches + fuzzy_matches + manual_matches:
        statement = all_by_id.get(match["statement_transaction_id"])
        ledger = all_by_id.get(match["ledger_transaction_id"])
        if statement is None or ledger is None:
            continue
        if not _is_debit(statement) or is_failed_transaction(statement):
            continue
        if is_failed_transaction(ledger):
            _add_ghost(statement, ledger["id"], "failed_notification_settled")

    summary = {
        "statement_total": len(statements),
        "ledger_total": len(ledgers),
        "exact_matches": len(exact_matches),
        "fuzzy_matches": len(fuzzy_matches),
        "manual_matches": len(manual_matches),
        "ambiguous": len(ambiguous_list),
        "duplicates": len(duplicates),
        "reversals": len(reversals),
        "unmatched_statement": len(unmatched_statements),
        "unmatched_ledger": len(unmatched_ledgers),
        "ghost_debits": len(ghost_debits),
        "reconciliation_gaps": len(ghost_debits),
    }

    report = {
        "user_id": user_id,
        "summary": summary,
        "exact_matches": exact_matches,
        "fuzzy_matches": fuzzy_matches,
        "manual_matches": manual_matches,
        "ambiguous": ambiguous_list,
        "duplicates": duplicates,
        "reversals": reversals,
        "ghost_debits": ghost_debits,
        "reconciliation_gaps": ghost_debits,
        "unmatched_statement": unmatched_statements,
        "unmatched_ledger": unmatched_ledgers,
    }
    return ReconcileOutcome(report=report, updates=updates)


def _public_transaction(
    txn: dict[str, Any], update: dict[str, Any] | None = None
) -> dict[str, Any]:
    result = dict(txn)
    if update:
        for key in (
            "status",
            "match_type",
            "matched_transaction_id",
            "match_score",
            "duplicate_of",
            "reversal_of",
            "ambiguous_count",
        ):
            if key in update:
                result[key] = update[key]
    return result
