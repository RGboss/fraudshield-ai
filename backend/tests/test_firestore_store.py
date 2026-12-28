from __future__ import annotations

import copy

from fastapi.testclient import TestClient

from app.firestore_store import FirestoreStore
from app.main import create_app
from app.parsing.models import ParsedStatement, ParsedTransaction

from tests.conftest import make_settings


class FakeSnapshot:
    def __init__(self, doc_id: str, data: dict | None) -> None:
        self.id = doc_id
        self._data = data
        self.exists = data is not None

    def to_dict(self) -> dict | None:
        return copy.deepcopy(self._data) if self._data is not None else None


class FakeDocument:
    def __init__(self, client, docs: dict, doc_id: str, path: tuple[str, ...]):
        self._client = client
        self._docs = docs
        self._id = doc_id
        self._path = path

    def _entry(self) -> dict:
        return self._docs.setdefault(
            self._id, {"data": {}, "collections": {}}
        )

    def set(self, data: dict) -> None:
        self._entry()["data"] = copy.deepcopy(data)
        self._client.write_paths.append("/".join(self._path))

    def get(self) -> FakeSnapshot:
        entry = self._docs.get(self._id)
        if entry is None:
            return FakeSnapshot(self._id, None)
        return FakeSnapshot(self._id, entry["data"])

    def delete(self) -> None:
        self._docs.pop(self._id, None)

    def collection(self, name: str):
        entry = self._entry()
        return FakeCollection(
            self._client,
            entry["collections"],
            name,
            self._path + (name,),
        )


class FakeCollection:
    def __init__(self, client, container: dict, name: str, path: tuple[str, ...]):
        self._client = client
        self._docs = container.setdefault(name, {})
        self._path = path

    def document(self, doc_id: str) -> FakeDocument:
        return FakeDocument(
            self._client, self._docs, doc_id, self._path + (doc_id,)
        )

    def stream(self):
        for doc_id in sorted(self._docs):
            snapshot = FakeSnapshot(doc_id, self._docs[doc_id]["data"])
            yield snapshot


class FakeFirestoreClient:
    def __init__(self) -> None:
        self.root: dict = {}
        self.write_paths: list[str] = []

    def collection(self, name: str) -> FakeCollection:
        return FakeCollection(self, self.root, name, (name,))


def _parsed_statement() -> ParsedStatement:
    return ParsedStatement(
        transactions=[
            ParsedTransaction(
                date="01/04/2025",
                value_date="01/04/2025",
                description="UPI/AMAZON PAY",
                merchant="Amazon",
                reference="UTR123456789",
                amount_paise=-125000,
                balance_paise=1000000,
                source_index=0,
                raw_source={"Narration": "UPI/AMAZON PAY"},
            )
        ],
        redaction_counts={"card": 1},
        file_type="csv",
        page_count=1,
    )


def _txn(key: str) -> dict:
    return {
        "idempotency_key": key,
        "date": "2025-04-01",
        "description": "UPI/AMAZON PAY",
        "merchant": "Amazon",
        "reference": "UTR123456789",
        "amount_paise": -125000,
        "direction": "debit",
    }


def test_firestore_store_scopes_all_writes_under_user_prefix():
    client = FakeFirestoreClient()
    store = FirestoreStore(client=client)

    upload_id, records = store.add_parsed_statement(
        "alice", _parsed_statement(), filename="statement.csv"
    )
    assert len(records) == 1
    record, created = store.add_internal_transaction_with_status(
        "alice", {**_txn("a1"), "id": "a1"}
    )
    assert created is True
    duplicate, created_again = store.add_internal_transaction_with_status(
        "alice", {**_txn("a1"), "id": "a1"}
    )
    assert created_again is False
    assert duplicate["id"] == record["id"]

    store.add_confirmed_pair("alice", records[0]["id"], record["id"])
    store.apply_reconciliation(
        "alice",
        {"summary": {"exact_matches": 1}},
        {record["id"]: {"status": "matched_exact", "match_type": "exact"}},
    )

    assert client.write_paths
    assert all(path.startswith("users/alice/") for path in client.write_paths)
    assert any(
        path.startswith("users/alice/transactions/") for path in client.write_paths
    )
    assert any(path.startswith("users/alice/uploads/") for path in client.write_paths)
    assert any(path.startswith("users/alice/meta/") for path in client.write_paths)
    assert store.get_report("alice") == {"summary": {"exact_matches": 1}}
    assert store.get_transaction("alice", record["id"])["status"] == "matched_exact"


def test_firestore_store_isolates_users_and_deletes_only_requested_user():
    client = FakeFirestoreClient()
    store = FirestoreStore(client=client)
    store.add_parsed_statement("alice", _parsed_statement(), filename="a.csv")
    store.add_internal_transaction_with_status(
        "alice", {**_txn("shared-key"), "id": "shared-key"}
    )
    store.add_parsed_statement("bob", _parsed_statement(), filename="b.csv")
    store.add_internal_transaction_with_status(
        "bob", {**_txn("shared-key"), "id": "shared-key"}
    )

    alice_txns = store.get_transactions("alice")
    bob_txns = store.get_transactions("bob")
    assert len(alice_txns) == 2
    assert len(bob_txns) == 2
    assert all(txn["user_id"] == "alice" for txn in alice_txns)
    assert all(txn["user_id"] == "bob" for txn in bob_txns)
    assert all(txn["merchant"] == "Amazon" for txn in alice_txns)
    assert sum(txn["id"] == "shared-key" for txn in alice_txns) == 1
    assert sum(txn["id"] == "shared-key" for txn in bob_txns) == 1

    deleted = store.delete_user_data("alice")
    assert deleted["transactions_deleted"] == 2
    assert deleted["uploads_deleted"] == 1
    assert store.get_transactions("alice") == []
    assert len(store.get_transactions("bob")) == 2


def test_api_with_firestore_backend_writes_only_under_authenticated_uid():
    client = FakeFirestoreClient()
    settings = make_settings(
        auth_mode="firebase",
        storage_backend="firestore",
    )
    store = FirestoreStore(client=client)
    app = create_app(
        settings,
        store=store,
        token_verifier=lambda token: "uid-firestore" if token == "ok" else _bad(),
    )
    with TestClient(app) as test_client:
        response = test_client.post(
            "/sync/transactions",
            headers={"Authorization": "Bearer ok"},
            json={"user_id": "other", "transactions": [_txn("idem-1")]},
        )
        assert response.status_code == 200
        assert response.json()["user_id"] == "uid-firestore"
        listed = test_client.get(
            "/transactions",
            headers={"Authorization": "Bearer ok"},
            params={"user_id": "other"},
        )
        assert listed.status_code == 200
        assert listed.json()["user_id"] == "uid-firestore"
        assert listed.json()["count"] == 1

    assert client.write_paths
    assert all(path.startswith("users/uid-firestore/") for path in client.write_paths)


def _bad():
    raise ValueError("invalid")
