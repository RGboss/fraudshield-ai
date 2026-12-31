from __future__ import annotations

import copy
import hashlib
import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .anomalies import normalize_anomaly_status, normalize_transaction_status
from .categorize import derive_category
from .encryption import FieldEncryptor, get_default_encryptor
from .parsing.models import ParsedStatement, ParsedTransaction
from .privacy import redact_text


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _statement_transaction_payload(user_id: str, txn: ParsedTransaction) -> dict[str, Any]:
    return {
        "user_id": user_id,
        "date": txn.date,
        "value_date": txn.value_date,
        "description": txn.description,
        "merchant": txn.merchant,
        "reference": txn.reference,
        "amount_paise": int(txn.amount_paise),
        "balance_paise": (
            None if txn.balance_paise is None else int(txn.balance_paise)
        ),
    }


def _canonical_statement_payload(user_id: str, txn: ParsedTransaction) -> str:
    return json.dumps(
        _statement_transaction_payload(user_id, txn),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )


def statement_transaction_hash(
    user_id: str, txn: ParsedTransaction, occurrence: int = 0
) -> str:
    payload = _statement_transaction_payload(user_id, txn)
    payload["occurrence"] = int(occurrence)
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class UserData:
    transactions: dict[str, dict[str, Any]] = field(default_factory=dict)
    report: dict[str, Any] | None = None
    uploads: list[dict[str, Any]] = field(default_factory=list)
    confirmed_pairs: list[tuple[str, str]] = field(default_factory=list)
    rejected_pairs: set[tuple[str, str]] = field(default_factory=set)
    rejected_statement_ids: set[str] = field(default_factory=set)


class InMemoryStore:
    """Thread-safe, in-memory local store.

    Only redacted, normalized transaction records are kept. Uploaded files
    and PDF passwords are never persisted.
    """

    def __init__(self, encryptor: FieldEncryptor | None = None) -> None:
        self._lock = threading.RLock()
        self._users: dict[str, UserData] = {}
        self._encryptor = encryptor or get_default_encryptor()

    def _encrypt_record(
        self, user_id: str, record: dict[str, Any]
    ) -> dict[str, Any]:
        return self._encryptor.encrypt_record(user_id, record)

    def _decrypt_record(
        self, user_id: str, record: dict[str, Any]
    ) -> dict[str, Any]:
        return self._encryptor.decrypt_record(user_id, record)

    def _user(self, user_id: str) -> UserData:
        if user_id not in self._users:
            self._users[user_id] = UserData()
        return self._users[user_id]

    @staticmethod
    def new_id(prefix: str) -> str:
        return f"{prefix}_{uuid.uuid4().hex}"

    def add_parsed_statement(
        self,
        user_id: str,
        parsed: ParsedStatement,
        *,
        filename: str,
        upload_id: str | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        safe_filename = redact_text(filename).text
        upload_id = upload_id or self.new_id("upload")
        with self._lock:
            user = self._user(user_id)
            records: list[dict[str, Any]] = []
            seen: dict[str, int] = {}
            for txn in parsed.transactions:
                signature = _canonical_statement_payload(user_id, txn)
                occurrence = seen.get(signature, 0)
                seen[signature] = occurrence + 1
                record_id = (
                    "stmt_"
                    f"{statement_transaction_hash(user_id, txn, occurrence)}"
                )
                if record_id in user.transactions:
                    records.append(
                        copy.deepcopy(
                            self._decrypt_record(
                                user_id, user.transactions[record_id]
                            )
                        )
                    )
                    continue
                record = self._record_from_parsed(
                    user_id,
                    txn,
                    source="statement",
                    source_file_id=upload_id,
                    source_filename=safe_filename,
                    record_id=record_id,
                )
                user.transactions[record["id"]] = self._encrypt_record(
                    user_id, record
                )
                records.append(copy.deepcopy(record))
            user.uploads.append(
                {
                    "upload_id": upload_id,
                    "filename": safe_filename,
                    "file_type": parsed.file_type,
                    "page_count": parsed.page_count,
                    "transaction_count": len(records),
                    "redaction_counts": dict(parsed.redaction_counts),
                    "uploaded_at": _utc_now(),
                }
            )
            return upload_id, records

    @staticmethod
    def _record_from_parsed(
        user_id: str,
        txn: ParsedTransaction,
        *,
        source: str,
        source_file_id: str | None,
        source_filename: str | None,
        record_id: str | None = None,
    ) -> dict[str, Any]:
        amount = int(txn.amount_paise)
        record = {
            "id": record_id
            or InMemoryStore.new_id("stmt" if source == "statement" else "ledg"),
            "user_id": user_id,
            "source": source,
            "date": txn.date,
            "value_date": txn.value_date,
            "description": txn.description,
            "merchant": txn.merchant,
            "reference": txn.reference,
            "amount_paise": amount,
            "direction": "debit" if amount < 0 else "credit",
            "balance_paise": txn.balance_paise,
            "source_file_id": source_file_id,
            "source_filename": source_filename,
            "source_index": txn.source_index,
            "source_fields": copy.deepcopy(txn.raw_source),
            "status": "unmatched",
            "match_type": None,
            "matched_transaction_id": None,
            "match_score": None,
            "duplicate_of": None,
            "reversal_of": None,
            "ambiguous_count": 0,
            "transaction_status": "SUCCESS",
            "lifecycle": "COMPLETED",
            "anomaly_status": "NONE",
            "anomaly_flags": [],
            "created_at": _utc_now(),
        }
        record["category"] = derive_category(record)
        return record

    def add_internal_transaction(
        self, user_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        record, _ = self.add_internal_transaction_with_status(user_id, payload)
        return record

    def add_internal_transaction_with_status(
        self, user_id: str, payload: dict[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        with self._lock:
            user = self._user(user_id)
            provided_id = payload.get("id")
            if provided_id and provided_id in user.transactions:
                return (
                    copy.deepcopy(
                        self._decrypt_record(
                            user_id, user.transactions[provided_id]
                        )
                    ),
                    False,
                )
            amount = int(payload["amount_paise"])
            anomaly_raw = payload.get("anomaly_status")
            if not anomaly_raw and payload.get("anomaly_flags"):
                anomaly_raw = payload.get("anomaly_flags")
            transaction_status = normalize_transaction_status(
                payload.get("transaction_status"), default="SUCCESS"
            )
            lifecycle = normalize_transaction_status(
                payload.get("lifecycle"),
                default="FAILED" if transaction_status == "FAILED" else "COMPLETED",
            )
            record = {
                "id": provided_id or self.new_id("ledg"),
                "user_id": user_id,
                "source": "ledger",
                "date": payload["date"],
                "value_date": payload.get("value_date"),
                "description": payload.get("description") or "",
                "merchant": payload.get("merchant"),
                "reference": payload.get("reference"),
                "amount_paise": amount,
                "direction": "debit" if amount < 0 else "credit",
                "balance_paise": payload.get("balance_paise"),
                "source_file_id": None,
                "source_filename": None,
                "source_index": len(user.transactions),
                "source_fields": {"origin": "internal_transaction"},
                "status": "unmatched",
                "match_type": None,
                "matched_transaction_id": None,
                "match_score": None,
                "duplicate_of": None,
                "reversal_of": None,
                "ambiguous_count": 0,
                "transaction_status": transaction_status,
                "lifecycle": lifecycle,
                "anomaly_status": normalize_anomaly_status(anomaly_raw),
                "anomaly_flags": list(payload.get("anomaly_flags") or []),
                "created_at": _utc_now(),
            }
            record["category"] = derive_category(
                {"category": payload.get("category"), **record}
            )
            user.transactions[record["id"]] = self._encrypt_record(
                user_id, record
            )
            return copy.deepcopy(record), True

    def add_statement_input(
        self, user_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        with self._lock:
            user = self._user(user_id)
            provided_id = payload.get("id")
            if provided_id and provided_id in user.transactions:
                return copy.deepcopy(
                    self._decrypt_record(
                        user_id, user.transactions[provided_id]
                    )
                )
            amount = int(payload["amount_paise"])
            anomaly_raw = payload.get("anomaly_status")
            if not anomaly_raw and payload.get("anomaly_flags"):
                anomaly_raw = payload.get("anomaly_flags")
            transaction_status = normalize_transaction_status(
                payload.get("transaction_status"), default="SUCCESS"
            )
            lifecycle = normalize_transaction_status(
                payload.get("lifecycle"),
                default="FAILED" if transaction_status == "FAILED" else "COMPLETED",
            )
            record = {
                "id": provided_id or self.new_id("stmt"),
                "user_id": user_id,
                "source": "statement",
                "date": payload["date"],
                "value_date": payload.get("value_date"),
                "description": payload.get("description") or "",
                "merchant": payload.get("merchant"),
                "reference": payload.get("reference"),
                "amount_paise": amount,
                "direction": "debit" if amount < 0 else "credit",
                "balance_paise": payload.get("balance_paise"),
                "source_file_id": None,
                "source_filename": None,
                "source_index": len(user.transactions),
                "source_fields": {"origin": "statement_transaction"},
                "status": "unmatched",
                "match_type": None,
                "matched_transaction_id": None,
                "match_score": None,
                "duplicate_of": None,
                "reversal_of": None,
                "ambiguous_count": 0,
                "transaction_status": transaction_status,
                "lifecycle": lifecycle,
                "anomaly_status": normalize_anomaly_status(anomaly_raw),
                "anomaly_flags": list(payload.get("anomaly_flags") or []),
                "created_at": _utc_now(),
            }
            record["category"] = derive_category(
                {"category": payload.get("category"), **record}
            )
            user.transactions[record["id"]] = self._encrypt_record(
                user_id, record
            )
            return copy.deepcopy(record)

    def get_transactions(
        self,
        user_id: str,
        *,
        source: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            user = self._users.get(user_id)
            if not user:
                return []
            values = [
                copy.deepcopy(self._decrypt_record(user_id, txn))
                for txn in user.transactions.values()
                if (source is None or txn.get("source") == source)
                and (status is None or txn.get("status") == status)
            ]
            values.sort(
                key=lambda t: (
                    str(t.get("date") or ""),
                    int(t.get("source_index") or 0),
                    str(t.get("id")),
                )
            )
            return values

    def get_all_transactions(self, user_id: str) -> list[dict[str, Any]]:
        return self.get_transactions(user_id)

    def get_transaction(self, user_id: str, transaction_id: str) -> dict[str, Any] | None:
        with self._lock:
            user = self._users.get(user_id)
            if not user:
                return None
            txn = user.transactions.get(transaction_id)
            if not txn:
                return None
            return copy.deepcopy(self._decrypt_record(user_id, txn))

    def get_reconciliation_state(
        self, user_id: str
    ) -> tuple[list[tuple[str, str]], set[tuple[str, str]], set[str]]:
        with self._lock:
            user = self._user(user_id)
            return (
                list(user.confirmed_pairs),
                set(user.rejected_pairs),
                set(user.rejected_statement_ids),
            )

    def apply_reconciliation(
        self, user_id: str, report: dict[str, Any], updates: dict[str, dict[str, Any]]
    ) -> None:
        with self._lock:
            user = self._user(user_id)
            for txn_id, update in updates.items():
                txn = user.transactions.get(txn_id)
                if txn is None:
                    continue
                txn["status"] = update.get("status", txn.get("status"))
                txn["match_type"] = update.get("match_type")
                txn["matched_transaction_id"] = update.get("matched_transaction_id")
                txn["match_score"] = update.get("match_score")
                txn["duplicate_of"] = update.get("duplicate_of")
                txn["reversal_of"] = update.get("reversal_of")
                txn["ambiguous_count"] = update.get("ambiguous_count", 0)
                if "reason" in update and update["reason"] is not None:
                    txn["reason"] = update["reason"]
                else:
                    txn.pop("reason", None)
                if "anomaly_flags" in update:
                    txn["anomaly_flags"] = list(update.get("anomaly_flags") or [])
                if "anomaly_status" in update:
                    txn["anomaly_status"] = normalize_anomaly_status(
                        update.get("anomaly_status")
                    )
            user.report = self._encryptor.encrypt_data(
                user_id, copy.deepcopy(report)
            )

    def get_report(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            user = self._users.get(user_id)
            if not user or user.report is None:
                return None
            return self._encryptor.decrypt_data(
                user_id, copy.deepcopy(user.report)
            )

    def add_confirmed_pair(self, user_id: str, statement_id: str, ledger_id: str) -> None:
        with self._lock:
            user = self._user(user_id)
            pair = (statement_id, ledger_id)
            # A source record can only be confirmed against one counterpart.
            user.confirmed_pairs[:] = [
                existing
                for existing in user.confirmed_pairs
                if existing != pair
                and existing[0] != statement_id
                and existing[1] != ledger_id
            ]
            user.confirmed_pairs.append(pair)
            user.rejected_pairs.discard(pair)
            user.rejected_statement_ids.discard(statement_id)

    def add_rejected_pair(
        self, user_id: str, statement_id: str, ledger_id: str | None
    ) -> None:
        with self._lock:
            user = self._user(user_id)
            if ledger_id:
                pair = (statement_id, ledger_id)
                user.rejected_pairs.add(pair)
                if pair in user.confirmed_pairs:
                    user.confirmed_pairs.remove(pair)
            else:
                user.rejected_statement_ids.add(statement_id)
                user.confirmed_pairs[:] = [
                    pair for pair in user.confirmed_pairs if pair[0] != statement_id
                ]

    def delete_user_data(self, user_id: str) -> dict[str, int]:
        with self._lock:
            user = self._users.pop(user_id, None)
            if not user:
                return {
                    "transactions_deleted": 0,
                    "uploads_deleted": 0,
                    "reports_deleted": 0,
                }
            return {
                "transactions_deleted": len(user.transactions),
                "uploads_deleted": len(user.uploads),
                "reports_deleted": 1 if user.report is not None else 0,
            }

    def reset(self) -> None:
        with self._lock:
            self._users.clear()
