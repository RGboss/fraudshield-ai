from __future__ import annotations

from typing import Any

from .ai import (
    build_ai_context,
    deterministic_template_explanation,
    request_gemini_explanation,
)
from .anomalies import analyze_transaction
from .config import Settings, settings as default_settings
from .parsing.csv_parser import parse_csv_statement
from .parsing.models import (
    FileTooLargeError,
    UnsupportedFileTypeError,
    ParsedStatement,
)
from .parsing.pdf_parser import parse_pdf_statement
from .parsing.xlsx_parser import parse_xlsx_statement
from .reconciliation import MatchOptions, reconcile_transactions
from .store import InMemoryStore


class ReconciliationError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def parse_statement_upload(
    *,
    filename: str,
    content_type: str | None,
    data: bytes,
    password: str | None,
    settings: Settings,
) -> ParsedStatement:
    if len(data) > settings.max_upload_bytes:
        raise FileTooLargeError(
            f"file exceeds maximum upload size of {settings.max_upload_bytes} bytes"
        )
    lower = (filename or "").lower()
    mime = (content_type or "").lower().split(";")[0].strip()
    is_pdf = lower.endswith(".pdf") or mime == "application/pdf" or data.lstrip().startswith(b"%PDF")
    is_xlsx = lower.endswith(".xlsx") or mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    is_csv = (
        lower.endswith(".csv")
        or mime in {"text/csv", "application/csv", "application/vnd.ms-excel", "text/plain"}
    )
    if is_pdf:
        return parse_pdf_statement(
            data, password=password, max_pages=settings.max_pdf_pages
        )
    if is_xlsx:
        return parse_xlsx_statement(data, password=password)
    if is_csv:
        return parse_csv_statement(data)
    raise UnsupportedFileTypeError("only CSV, XLSX and PDF statement files are supported")


def resolve_options(
    *,
    settings: Settings,
    date_tolerance_days: int | None = None,
    amount_tolerance_paise: int | None = None,
    merchant_threshold: float | None = None,
    reversal_window_days: int | None = None,
) -> MatchOptions:
    return MatchOptions(
        date_tolerance_days=(
            settings.recon_date_tolerance_days
            if date_tolerance_days is None
            else max(0, date_tolerance_days)
        ),
        amount_tolerance_paise=(
            settings.recon_amount_tolerance_paise
            if amount_tolerance_paise is None
            else max(0, amount_tolerance_paise)
        ),
        merchant_threshold=(
            settings.recon_merchant_threshold
            if merchant_threshold is None
            else min(1.0, max(0.0, merchant_threshold))
        ),
        reversal_window_days=(
            settings.recon_reversal_window_days
            if reversal_window_days is None
            else max(0, reversal_window_days)
        ),
        ambiguity_merchant_floor=min(
            1.0, max(0.0, settings.recon_max_fuzzy_ambiguous_score)
        ),
    )


def reconcile_user(
    store: InMemoryStore,
    user_id: str,
    *,
    options: MatchOptions,
) -> dict[str, Any]:
    transactions = store.get_all_transactions(user_id)
    statements = [t for t in transactions if t.get("source") == "statement"]
    ledgers = [t for t in transactions if t.get("source") == "ledger"]
    confirmed, rejected, rejected_statements = store.get_reconciliation_state(user_id)
    outcome = reconcile_transactions(
        statements,
        ledgers,
        confirmed_pairs=confirmed,
        rejected_pairs=rejected,
        rejected_statement_ids=rejected_statements,
        options=options,
        user_id=user_id,
    )
    store.apply_reconciliation(user_id, outcome.report, outcome.updates)
    return outcome.report


def explain_transaction_record(
    *,
    transaction: dict[str, Any],
    all_transactions: list[dict[str, Any]],
    user_id: str,
) -> dict[str, Any]:
    analysis = analyze_transaction(transaction, all_transactions)
    ai_context = build_ai_context(transaction, analysis)
    explanation = request_gemini_explanation(ai_context)
    used_gemini = explanation is not None
    if not used_gemini:
        explanation = deterministic_template_explanation(analysis, transaction)
    return {
        "transaction_id": transaction.get("id"),
        "user_id": user_id,
        "anomaly_status": analysis["status"],
        "deterministic_anomaly_status": analysis["status"],
        "anomaly_flags": analysis["flags"],
        "anomaly_flag_details": analysis["details"],
        "risk_level": analysis["risk_level"],
        "anomaly_score": analysis.get("anomaly_score", 0.0),
        "risk_score": analysis.get("risk_score", 0.0),
        "score": analysis.get("score", 0.0),
        "outlier_score": analysis.get("outlier_score", 0.0),
        "outlier_method": analysis.get("outlier_method"),
        "explanation": explanation,
        "source": "gemini" if used_gemini else "template",
        "explanation_source": "gemini" if used_gemini else "deterministic_template",
        "provider": "gemini" if used_gemini else "deterministic_template",
        "used_gemini": used_gemini,
        "fallback": not used_gemini,
    }


def confirm_reconciliation(
    store: InMemoryStore,
    user_id: str,
    *,
    statement_transaction_id: str,
    ledger_transaction_id: str | None,
    decision: str,
    options: MatchOptions,
) -> dict[str, Any]:
    statement_record = store.get_transaction(user_id, statement_transaction_id)
    if statement_record is None:
        raise ReconciliationError(
            "transaction_not_found",
            f"statement transaction not found: {statement_transaction_id}",
        )
    ledger_record = (
        store.get_transaction(user_id, ledger_transaction_id)
        if ledger_transaction_id
        else None
    )
    if ledger_transaction_id and ledger_record is None:
        raise ReconciliationError(
            "transaction_not_found",
            f"ledger transaction not found: {ledger_transaction_id}",
        )

    if decision == "reject":
        if ledger_record is not None:
            if statement_record["source"] == "ledger" and ledger_record["source"] == "statement":
                statement_record, ledger_record = ledger_record, statement_record
            elif statement_record["source"] != "statement" or ledger_record["source"] != "ledger":
                raise ReconciliationError(
                    "invalid_pair",
                    "one statement and one ledger transaction are required",
                )
            statement_id = statement_record["id"]
            ledger_id: str | None = ledger_record["id"]
        else:
            if statement_record["source"] != "statement":
                raise ReconciliationError(
                    "invalid_transaction", "statement transaction required"
                )
            statement_id = statement_record["id"]
            ledger_id = None
        store.add_rejected_pair(user_id, statement_id, ledger_id)
        report = reconcile_user(store, user_id, options=options)
        return {
            "status": "rejected",
            "statement_transaction_id": statement_id,
            "ledger_transaction_id": ledger_id,
            "report": report,
        }

    if ledger_record is None:
        raise ReconciliationError(
            "missing_ledger_transaction",
            "ledger_transaction_id is required to confirm a match",
        )
    if statement_record["source"] == ledger_record["source"]:
        raise ReconciliationError(
            "invalid_pair", "one statement and one ledger transaction are required"
        )
    if statement_record["source"] == "ledger":
        statement_record, ledger_record = ledger_record, statement_record
    statement_id = statement_record["id"]
    ledger_id = ledger_record["id"]
    store.add_confirmed_pair(user_id, statement_id, ledger_id)
    report = reconcile_user(store, user_id, options=options)
    matched = next(
        (
            match
            for match in report["manual_matches"]
            if match["statement_transaction_id"] == statement_id
            and match["ledger_transaction_id"] == ledger_id
        ),
        None,
    )
    return {
        "status": "confirmed",
        "match": matched,
        "statement_transaction_id": statement_id,
        "ledger_transaction_id": ledger_id,
        "report": report,
    }
