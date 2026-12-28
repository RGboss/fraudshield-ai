from __future__ import annotations

from app.sqlite_store import SqliteStore


def _txn() -> dict:
    return {
        "id": "tx1",
        "date": "2025-04-01",
        "description": "UPI/AMAZON PAY",
        "merchant": "Amazon",
        "reference": "UTR123456789",
        "amount_paise": -125000,
        "direction": "debit",
    }


def test_sqlite_store_persists_user_data_across_instances(tmp_path):
    db_path = str(tmp_path / "fraudshield.sqlite3")
    first = SqliteStore(db_path)
    first.add_internal_transaction_with_status("alice", _txn())
    first.add_confirmed_pair("alice", "statement-1", "ledger-1")
    first.close()

    second = SqliteStore(db_path)
    transactions = second.get_transactions("alice")
    assert len(transactions) == 1
    assert transactions[0]["id"] == "tx1"
    confirmed, _, _ = second.get_reconciliation_state("alice")
    assert confirmed == [("statement-1", "ledger-1")]
    deleted = second.delete_user_data("alice")
    assert deleted["transactions_deleted"] == 1
    assert second.get_transactions("alice") == []
    second.close()


def test_sqlite_store_in_memory_default_keeps_users_isolated():
    store = SqliteStore()
    store.add_internal_transaction_with_status("alice", _txn())
    assert len(store.get_transactions("alice")) == 1
    assert store.get_transactions("bob") == []
    store.close()
