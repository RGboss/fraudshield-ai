from __future__ import annotations

import copy
from typing import Any, Iterable

from .anomalies import normalize_anomaly_status, normalize_transaction_status
from .categorize import derive_category
from .encryption import FieldEncryptor, get_default_encryptor
from .parsing.models import ParsedStatement
from .privacy import redact_text
from .store import (
    InMemoryStore,
    _canonical_statement_payload,
    _utc_now,
    statement_transaction_hash,
)


_META_COLLECTION = "meta"
_META_DOC = "reconciliation"


def _create_firestore_client(project_id: str | None = None) -> Any:
    try:
        from google.cloud import firestore
    except ImportError as exc:
        raise RuntimeError(
            "google-cloud-firestore is required when STORAGE_BACKEND=firestore"
        ) from exc
    if project_id:
        return firestore.Client(project=project_id)
    return firestore.Client()


def _snapshot_data(snapshot: Any) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    exists = getattr(snapshot, "exists", True)
    if exists is False:
        return None
    if hasattr(snapshot, "to_dict"):
        data = snapshot.to_dict()
    elif isinstance(snapshot, dict):
        data = snapshot
    else:
        return None
    if data is None:
        return None
    return copy.deepcopy(dict(data))


class FirestoreStore:
    """Firestore-backed store scoped under ``users/{uid}/...``.

    Every document read/write lives below ``users/{uid}`` so one user's data
    can never bleed into another user's namespace.
    """

    def __init__(
        self,
        client: Any | None = None,
        *,
        project_id: str | None = None,
        encryptor: FieldEncryptor | None = None,
    ) -> None:
        self._client = client if client is not None else _create_firestore_client(
            project_id
        )
        self._encryptor = encryptor or get_default_encryptor()

    @staticmethod
    def new_id(prefix: str) -> str:
        return InMemoryStore.new_id(prefix)

    # -- path helpers -----------------------------------------------------
    def _user_ref(self, user_id: str) -> Any:
        return self._client.collection("users").document(user_id)

    def _collection(self, user_id: str, name: str) -> Any:
        return self._user_ref(user_id).collection(name)

    def _doc_ref(self, user_id: str, collection: str, doc_id: str) -> Any:
        return self._collection(user_id, collection).document(doc_id)

    def _get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None:
        snapshot = self._doc_ref(user_id, collection, doc_id).get()
        data = _snapshot_data(snapshot)
        if data is not None and collection in {"transactions", "meta"}:
            data = self._encryptor.decrypt_data(user_id, data)
        return data

    def _set_doc(
        self,
        user_id: str,
        collection: str,
        doc_id: str,
        data: dict[str, Any],
    ) -> None:
        stored = copy.deepcopy(data)
        if collection in {"transactions", "meta"}:
            stored = self._encryptor.encrypt_data(user_id, stored)
        self._doc_ref(user_id, collection, doc_id).set(stored)

    def _list_collection(
        self, user_id: str, collection: str
    ) -> list[tuple[str, dict[str, Any]]]:
        results: list[tuple[str, dict[str, Any]]] = []
        for snapshot in self._collection(user_id, collection).stream():
            data = _snapshot_data(snapshot)
            if data is None:
                continue
            doc_id = getattr(snapshot, "id", None) or data.get("id")
            if not doc_id:
                continue
            results.append((str(doc_id), data))
        return results

    # -- reconciliation metadata -----------------------------------------
    def _get_meta(self, user_id: str) -> dict[str, Any]:
        data = self._get_doc(user_id, _META_COLLECTION, _META_DOC) or {}
        return {
            "report": data.get("report"),
            "confirmed_pairs": [
                (str(pair[0]), str(pair[1]))
                for pair in data.get("confirmed_pairs", [])
            ],
            "rejected_pairs": {
                (str(pair[0]), str(pair[1]))
                for pair in data.get("rejected_pairs", [])
            },
            "rejected_statement_ids": set(data.get("rejected_statement_ids", [])),
        }

    def _save_meta(self, user_id: str, meta: dict[str, Any]) -> None:
        self._set_doc(
            user_id,
            _META_COLLECTION,
            _META_DOC,
            {
                "report": meta.get("report"),
                "confirmed_pairs": [
                    list(pair) for pair in meta.get("confirmed_pairs", [])
                ],
                "rejected_pairs": [
                    list(pair) for pair in meta.get("rejected_pairs", [])
                ],
                "rejected_statement_ids": sorted(
                    meta.get("rejected_statement_ids", set())
                ),
                "updated_at": _utc_now(),
            },
        )

    # -- writes -----------------------------------------------------------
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
            existing = self._get_doc(user_id, "transactions", record_id)
            if existing is not None:
                records.append(copy.deepcopy(existing))
                continue
            record = InMemoryStore._record_from_parsed(
                user_id,
                txn,
                source="statement",
                source_file_id=upload_id,
                source_filename=safe_filename,
                record_id=record_id,
            )
            self._set_doc(user_id, "transactions", record["id"], record)
            records.append(copy.deepcopy(record))
        self._set_doc(
            user_id,
            "uploads",
            upload_id,
            {
                "upload_id": upload_id,
                "filename": safe_filename,
                "file_type": parsed.file_type,
                "page_count": parsed.page_count,
                "transaction_count": len(records),
                "redaction_counts": dict(parsed.redaction_counts),
                "uploaded_at": _utc_now(),
            },
        )
        return upload_id, records

    def add_internal_transaction(
        self, user_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        record, _ = self.add_internal_transaction_with_status(user_id, payload)
        return record

    def add_internal_transaction_with_status(
        self, user_id: str, payload: dict[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        provided_id = payload.get("id")
        if provided_id:
            existing = self._get_doc(user_id, "transactions", str(provided_id))
            if existing is not None:
                return existing, False
        existing_count = len(self._list_collection(user_id, "transactions"))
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
            "id": str(provided_id) if provided_id else self.new_id("ledg"),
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
            "source_index": existing_count,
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
        self._set_doc(user_id, "transactions", record["id"], record)
        return copy.deepcopy(record), True

    def add_statement_input(
        self, user_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        provided_id = payload.get("id")
        if provided_id:
            existing = self._get_doc(user_id, "transactions", str(provided_id))
            if existing is not None:
                return existing
        existing_count = len(self._list_collection(user_id, "transactions"))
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
            "id": str(provided_id) if provided_id else self.new_id("stmt"),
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
            "source_index": existing_count,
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
        self._set_doc(user_id, "transactions", record["id"], record)
        return copy.deepcopy(record)

    # -- reads ------------------------------------------------------------
    def get_transactions(
        self,
        user_id: str,
        *,
        source: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        values = [
            self._encryptor.decrypt_data(user_id, data)
            for _, data in self._list_collection(user_id, "transactions")
            if (source is None or data.get("source") == source)
            and (status is None or data.get("status") == status)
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

    def get_transaction(
        self, user_id: str, transaction_id: str
    ) -> dict[str, Any] | None:
        return self._get_doc(user_id, "transactions", transaction_id)

    def get_reconciliation_state(
        self, user_id: str
    ) -> tuple[list[tuple[str, str]], set[tuple[str, str]], set[str]]:
        meta = self._get_meta(user_id)
        return (
            list(meta["confirmed_pairs"]),
            set(meta["rejected_pairs"]),
            set(meta["rejected_statement_ids"]),
        )

    def apply_reconciliation(
        self, user_id: str, report: dict[str, Any], updates: dict[str, dict[str, Any]]
    ) -> None:
        for txn_id, update in updates.items():
            txn = self._get_doc(user_id, "transactions", txn_id)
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
            self._set_doc(user_id, "transactions", txn_id, txn)
        meta = self._get_meta(user_id)
        meta["report"] = copy.deepcopy(report)
        self._save_meta(user_id, meta)

    def get_report(self, user_id: str) -> dict[str, Any] | None:
        meta = self._get_meta(user_id)
        report = meta.get("report")
        return copy.deepcopy(report) if report is not None else None

    def add_confirmed_pair(
        self, user_id: str, statement_id: str, ledger_id: str
    ) -> None:
        meta = self._get_meta(user_id)
        pair = (statement_id, ledger_id)
        confirmed = [
            existing
            for existing in meta["confirmed_pairs"]
            if existing != pair
            and existing[0] != statement_id
            and existing[1] != ledger_id
        ]
        confirmed.append(pair)
        meta["confirmed_pairs"] = confirmed
        meta["rejected_pairs"].discard(pair)
        meta["rejected_statement_ids"].discard(statement_id)
        self._save_meta(user_id, meta)

    def add_rejected_pair(
        self, user_id: str, statement_id: str, ledger_id: str | None
    ) -> None:
        meta = self._get_meta(user_id)
        if ledger_id:
            pair = (statement_id, ledger_id)
            meta["rejected_pairs"].add(pair)
            meta["confirmed_pairs"] = [
                existing
                for existing in meta["confirmed_pairs"]
                if existing != pair
            ]
        else:
            meta["rejected_statement_ids"].add(statement_id)
            meta["confirmed_pairs"] = [
                existing
                for existing in meta["confirmed_pairs"]
                if existing[0] != statement_id
            ]
        self._save_meta(user_id, meta)

    # -- deletion ---------------------------------------------------------
    def _delete_collection(self, user_id: str, collection: str) -> int:
        docs = self._list_collection(user_id, collection)
        for doc_id, _ in docs:
            try:
                self._doc_ref(user_id, collection, doc_id).delete()
            except Exception:
                pass
        return len(docs)

    def delete_user_data(self, user_id: str) -> dict[str, int]:
        meta = self._get_doc(user_id, _META_COLLECTION, _META_DOC)
        report_present = bool(meta and meta.get("report") is not None)
        transactions_deleted = self._delete_collection(user_id, "transactions")
        uploads_deleted = self._delete_collection(user_id, "uploads")
        self._delete_collection(user_id, _META_COLLECTION)
        try:
            self._user_ref(user_id).delete()
        except Exception:
            pass
        return {
            "transactions_deleted": transactions_deleted,
            "uploads_deleted": uploads_deleted,
            "reports_deleted": 1 if report_present else 0,
        }

    def reset(self) -> None:
        users: Iterable[Any] = self._client.collection("users").stream()
        for snapshot in users:
            data = _snapshot_data(snapshot)
            if data is None:
                continue
            user_id = getattr(snapshot, "id", None)
            if user_id:
                self.delete_user_data(str(user_id))
