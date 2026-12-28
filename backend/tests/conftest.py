from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import InMemoryStore


def make_settings(**overrides) -> Settings:
    defaults = dict(
        max_upload_bytes=10 * 1024 * 1024,
        max_pdf_pages=50,
        recon_date_tolerance_days=3,
        recon_amount_tolerance_paise=100,
        recon_merchant_threshold=0.72,
        recon_reversal_window_days=30,
        recon_max_fuzzy_ambiguous_score=0.35,
    )
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture
def store() -> InMemoryStore:
    return InMemoryStore()


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def app(settings: Settings, store: InMemoryStore):
    return create_app(app_settings=settings, store=store)


@pytest.fixture
def client(app) -> TestClient:
    with TestClient(app) as test_client:
        yield test_client
