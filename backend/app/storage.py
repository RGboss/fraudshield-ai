from __future__ import annotations

from typing import Any

from .config import Settings
from .firestore_store import FirestoreStore
from .sqlite_store import SqliteStore
from .store import InMemoryStore


def build_store(settings: Settings, *, firestore_client: Any = None) -> Any:
    backend = settings.normalized_storage_backend
    if backend == "firestore":
        return FirestoreStore(
            client=firestore_client,
            project_id=settings.firebase_project_id,
        )
    if backend == "sqlite":
        return SqliteStore(settings.sqlite_path)
    raise ValueError(
        f"unsupported STORAGE_BACKEND={settings.storage_backend!r}; "
        "expected 'sqlite' or 'firestore'"
    )


__all__ = ["InMemoryStore", "SqliteStore", "FirestoreStore", "build_store"]
