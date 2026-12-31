from __future__ import annotations

import os
from dataclasses import dataclass


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _str_env(name: str, default: str) -> str:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip()


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    max_upload_bytes: int = 10 * 1024 * 1024
    max_pdf_pages: int = 50
    recon_date_tolerance_days: int = 3
    recon_amount_tolerance_paise: int = 100
    recon_merchant_threshold: float = 0.72
    recon_reversal_window_days: int = 30
    recon_max_fuzzy_ambiguous_score: float = 0.45
    auth_mode: str = "dev"
    storage_backend: str = "sqlite"
    sqlite_path: str = ""
    firebase_project_id: str | None = None
    session_secret: str = ""
    session_ttl_seconds: int = 60 * 60 * 24 * 7
    session_cookie_secure: bool = True

    @property
    def normalized_auth_mode(self) -> str:
        return (self.auth_mode or "dev").strip().lower()

    @property
    def normalized_storage_backend(self) -> str:
        return (self.storage_backend or "sqlite").strip().lower()

    @classmethod
    def from_env(cls) -> "Settings":
        project_id = _str_env("FIREBASE_PROJECT_ID", "") or _str_env(
            "GOOGLE_CLOUD_PROJECT", ""
        )
        return cls(
            max_upload_bytes=_int_env("MAX_UPLOAD_BYTES", cls.max_upload_bytes),
            max_pdf_pages=_int_env("MAX_PDF_PAGES", cls.max_pdf_pages),
            recon_date_tolerance_days=_int_env(
                "RECON_DATE_TOLERANCE_DAYS", cls.recon_date_tolerance_days
            ),
            recon_amount_tolerance_paise=_int_env(
                "RECON_AMOUNT_TOLERANCE_PAISE", cls.recon_amount_tolerance_paise
            ),
            recon_merchant_threshold=_float_env(
                "RECON_MERCHANT_THRESHOLD", cls.recon_merchant_threshold
            ),
            recon_reversal_window_days=_int_env(
                "RECON_REVERSAL_WINDOW_DAYS", cls.recon_reversal_window_days
            ),
            recon_max_fuzzy_ambiguous_score=_float_env(
                "RECON_AMBIGUITY_SCORE", cls.recon_max_fuzzy_ambiguous_score
            ),
            auth_mode=_str_env("AUTH_MODE", "dev").lower(),
            storage_backend=_str_env("STORAGE_BACKEND", "sqlite").lower(),
            sqlite_path=_str_env("SQLITE_PATH", ""),
            firebase_project_id=project_id or None,
            session_secret=_str_env("SESSION_SECRET", ""),
            session_ttl_seconds=_int_env(
                "SESSION_TTL_SECONDS", cls.session_ttl_seconds
            ),
            session_cookie_secure=_bool_env(
                "SESSION_COOKIE_SECURE", cls.session_cookie_secure
            ),
        )


settings = Settings.from_env()
