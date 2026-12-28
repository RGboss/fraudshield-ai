from __future__ import annotations

import copy
import json
import sqlite3
import threading
from typing import Any

from .parsing.models import ParsedStatement
from .store import InMemoryStore, UserData


class SqliteStore(InMemoryStore):
    """Local SQLite-backed store.

    User records are persisted as JSON documents keyed by user_id, keeping the
    same interface and semantics as the in-memory store. An empty path or
    ``:memory:`` uses an in-memory SQLite database.
    """

    def __init__(self, path: str = "") -> None:
        super().__init__()
        self._db_path = path.strip() or ":memory:"
        self._conn = sqlite3.connect(
            self._db_path, check_same_thread=False, isolation_level=None
        )
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS users ("
            "user_id TEXT PRIMARY KEY, data TEXT NOT NULL)"
        )
        self._load()

    def _load(self) -> None:
        with self._lock:
            rows = self._conn.execute("SELECT user_id, data FROM users").fetchall()
            self._users.clear()
            for user_id, raw in rows:
                payload = json.loads(raw)
                self._users[user_id] = UserData(
                    transactions=payload.get("transactions", {}),
                    report=payload.get("report"),
                    uploads=payload.get("uploads", []),
                    confirmed_pairs=[
                        (str(pair[0]), str(pair[1]))
                        for pair in payload.get("confirmed_pairs", [])
                    ],
                    rejected_pairs={
                        (str(pair[0]), str(pair[1]))
                        for pair in payload.get("rejected_pairs", [])
                    },
                    rejected_statement_ids=set(
                        payload.get("rejected_statement_ids", [])
                    ),
                )

    @staticmethod
    def _serialize(user: UserData) -> str:
        return json.dumps(
            {
                "transactions": user.transactions,
                "report": user.report,
                "uploads": user.uploads,
                "confirmed_pairs": [list(pair) for pair in user.confirmed_pairs],
                "rejected_pairs": [list(pair) for pair in user.rejected_pairs],
                "rejected_statement_ids": sorted(user.rejected_statement_ids),
            },
            separators=(",", ":"),
            default=str,
        )

    def _save_all(self) -> None:
        with self._lock:
            with self._conn:
                for user_id, user in self._users.items():
                    self._conn.execute(
                        "INSERT INTO users (user_id, data) VALUES (?, ?) "
                        "ON CONFLICT(user_id) DO UPDATE SET data = excluded.data",
                        (user_id, self._serialize(user)),
                    )

    def _save_user(self, user_id: str) -> None:
        with self._lock:
            user = self._users.get(user_id)
            with self._conn:
                if user is None:
                    self._conn.execute(
                        "DELETE FROM users WHERE user_id = ?", (user_id,)
                    )
                else:
                    self._conn.execute(
                        "INSERT INTO users (user_id, data) VALUES (?, ?) "
                        "ON CONFLICT(user_id) DO UPDATE SET data = excluded.data",
                        (user_id, self._serialize(user)),
                    )

    def add_parsed_statement(
        self,
        user_id: str,
        parsed: ParsedStatement,
        *,
        filename: str,
        upload_id: str | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        result = super().add_parsed_statement(
            user_id, parsed, filename=filename, upload_id=upload_id
        )
        self._save_user(user_id)
        return result

    def add_internal_transaction_with_status(
        self, user_id: str, payload: dict[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        result = super().add_internal_transaction_with_status(user_id, payload)
        if result[1]:
            self._save_user(user_id)
        return result

    def add_statement_input(
        self, user_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        result = super().add_statement_input(user_id, payload)
        self._save_user(user_id)
        return result

    def apply_reconciliation(
        self, user_id: str, report: dict[str, Any], updates: dict[str, dict[str, Any]]
    ) -> None:
        super().apply_reconciliation(user_id, report, updates)
        self._save_user(user_id)

    def add_confirmed_pair(self, user_id: str, statement_id: str, ledger_id: str) -> None:
        super().add_confirmed_pair(user_id, statement_id, ledger_id)
        self._save_user(user_id)

    def add_rejected_pair(
        self, user_id: str, statement_id: str, ledger_id: str | None
    ) -> None:
        super().add_rejected_pair(user_id, statement_id, ledger_id)
        self._save_user(user_id)

    def delete_user_data(self, user_id: str) -> dict[str, int]:
        result = super().delete_user_data(user_id)
        self._save_user(user_id)
        return result

    def reset(self) -> None:
        super().reset()
        with self._lock:
            with self._conn:
                self._conn.execute("DELETE FROM users")

    def close(self) -> None:
        with self._lock:
            self._conn.close()
