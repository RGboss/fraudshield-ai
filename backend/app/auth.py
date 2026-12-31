from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from .config import Settings


SESSION_COOKIE_NAME = "fs_session"
_PBKDF2_PREFIX = "pbkdf2_sha256"
_PBKDF2_ITERATIONS = 310_000
_EMAIL_LOCAL_RE = re.compile(r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+$")
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_TLD_RE = re.compile(r"^(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$")

_DISPOSABLE_EMAIL_DOMAINS = frozenset(
    {
        "10minutemail.com",
        "10minutemail.net",
        "10minutemail.org",
        "20minutemail.com",
        "33mail.com",
        "anonbox.net",
        "anonymbox.com",
        "burnermail.io",
        "byom.de",
        "deadaddress.com",
        "dispostable.com",
        "discard.email",
        "discardmail.com",
        "discardmail.de",
        "dodgit.com",
        "dropmail.me",
        "emailfake.com",
        "emailondeck.com",
        "emailsensei.com",
        "emailtemporario.com.br",
        "fakeinbox.com",
        "fakemail.fr",
        "fakemail.net",
        "fakemailgenerator.com",
        "fansworldwide.de",
        "filzmail.com",
        "get2mail.fr",
        "getairmail.com",
        "getnada.com",
        "getonemail.com",
        "gettempmail.com",
        "grr.la",
        "guerrillamail.biz",
        "guerrillamail.com",
        "guerrillamail.de",
        "guerrillamail.info",
        "guerrillamail.net",
        "guerrillamail.org",
        "guerrillamailblock.com",
        "harakirimail.com",
        "hidebox.org",
        "imails.info",
        "inboxalias.com",
        "jetable.com",
        "jetable.fr.nf",
        "jetable.net",
        "jetable.org",
        "jourrapide.com",
        "kurzepost.de",
        "lookugly.com",
        "lroid.com",
        "mailforspam.com",
        "mailfreeonline.com",
        "maildrop.cc",
        "mailinator.com", "maildrop.cc",
        "mailinator.net",
        "mailinator.org",
        "mailinator2.com",
        "mailismagic.com",
        "mailnesia.com",
        "mailnull.com",
        "mailscrap.com",
        "mailtemp.info",
        "mailtothis.com",
        "mailtrash.net",
        "mintemail.com",
        "mohmal.com",
        "mt2015.com",
        "mytemp.email",
        "mytempemail.com",
        "nospamfor.us",
        "nowmymail.com",
        "objectmail.com",
        "obobbo.com",
        "oneoffemail.com",
        "onewaymail.com",
        "owlpic.com",
        "proxymail.eu",
        "punkass.com",
        "rcpt.at",
        "recode.me",
        "safe-mail.net",
        "sharklasers.com",
        "shieldemail.com",
        "sneakemail.com",
        "sofort-mail.de",
        "spamgourmet.com",
        "spamherelots.com",
        "spamhereplease.com",
        "spamobox.com",
        "spamspot.com",
        "spamthis.co.uk",
        "spamthisplease.com",
        "superrito.com",
        "temp-mail.io",
        "temp-mail.org",
        "temp-mail.ru",
        "tempail.com",
        "tempemail.co",
        "tempemail.com",
        "tempemail.net",
        "tempinbox.com",
        "tempmail.com",
        "tempmail.net",
        "tempmail.org",
        "tempmailaddress.com",
        "tempr.email",
        "temporaryemail.net",
        "temporaryforwarding.com",
        "temporaryinbox.com",
        "thankyou2010.com",
        "throwawaymail.com",
        "thismail.net",
        "trash-mail.com",
        "trash-mail.de",
        "trash2009.com",
        "trashemail.de",
        "trashmail.com",
        "trashmail.de",
        "trashmail.me",
        "trashmail.net",
        "trashmail.org",
        "trashymail.com",
        "trialmail.de",
        "turual.com",
        "tyldd.com",
        "uggsrock.com",
        "wegwerfmail.de",
        "wegwerfmail.net",
        "wegwerfmail.org",
        "wh4f.org",
        "whyspam.me",
        "willselfdestruct.com",
        "wronghead.com",
        "yopmail.com",
        "yopmail.fr",
        "yopmail.net",
    }
)


class AuthenticationError(Exception):
    """Raised when a request cannot be authenticated."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "unauthorized",
        status_code: int = 401,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


TokenVerifier = Callable[[str], Any]


def extract_bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.strip():
        raise AuthenticationError("missing Authorization Bearer token")
    scheme, _, token = authorization.strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationError("invalid Authorization header; expected Bearer token")
    return token.strip()


def verify_firebase_token(token: str, *, project_id: str | None = None) -> str:
    """Verify a Firebase ID token and return its uid.

    firebase-admin is imported lazily so local/dev deployments do not need cloud
    dependencies installed.
    """
    try:
        import firebase_admin
        from firebase_admin import auth as firebase_auth
    except ImportError as exc:
        raise AuthenticationError(
            "firebase-admin is not installed; cannot verify Firebase tokens"
        ) from exc

    if not getattr(firebase_admin, "_apps", None):
        try:
            options = {"projectId": project_id} if project_id else None
            firebase_admin.initialize_app(options=options)
        except Exception:
            # Another worker/initializer may have initialized the default app,
            # or credentials may be supplied lazily by the runtime.
            pass

    try:
        decoded = firebase_auth.verify_id_token(token)
    except Exception as exc:
        raise AuthenticationError("invalid or expired Firebase token") from exc

    uid = None
    if isinstance(decoded, dict):
        uid = decoded.get("uid") or decoded.get("sub") or decoded.get("user_id")
    if not isinstance(uid, str) or not uid.strip():
        raise AuthenticationError("Firebase token does not contain a valid uid")
    return uid.strip()


def _run_verifier(
    verifier: Any,
    token: str,
    *,
    project_id: str | None,
) -> str:
    if verifier is None:
        return verify_firebase_token(token, project_id=project_id)
    try:
        if hasattr(verifier, "verify_token"):
            result = verifier.verify_token(token)
        elif hasattr(verifier, "verify_id_token"):
            result = verifier.verify_id_token(token)
        else:
            result = verifier(token)
    except AuthenticationError:
        raise
    except Exception as exc:
        raise AuthenticationError("invalid or expired Firebase token") from exc

    if isinstance(result, dict):
        result = result.get("uid") or result.get("sub") or result.get("user_id")
    if not isinstance(result, str) or not result.strip():
        raise AuthenticationError("token verifier did not return a valid uid")
    return result.strip()


def authenticate_request(
    authorization: str | None,
    settings: Settings,
    *,
    verifier: Any = None,
) -> str | None:
    """Return the authenticated uid, or None when running in dev mode."""
    if settings.normalized_auth_mode != "firebase":
        return None
    token = extract_bearer_token(authorization)
    return _run_verifier(
        verifier,
        token,
        project_id=settings.firebase_project_id,
    )


# --- First-party account authentication -------------------------------------


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def normalize_email(email: str) -> str:
    if not isinstance(email, str):
        return ""
    return email.strip().lower()


def _is_valid_domain(domain: str) -> bool:
    if not domain or len(domain) > 253:
        return False
    if domain.startswith(".") or domain.endswith(".") or ".." in domain:
        return False
    labels = domain.split(".")
    if len(labels) < 2:
        return False
    if any(not _DOMAIN_LABEL_RE.match(label) for label in labels):
        return False
    tld = labels[-1]
    if len(tld) < 2 or not _TLD_RE.match(tld):
        return False
    return True


def is_disposable_email_domain(domain: str) -> bool:
    domain = (domain or "").strip().lower().rstrip(".")
    if not domain:
        return False
    if domain in _DISPOSABLE_EMAIL_DOMAINS:
        return True
    return any(
        domain.endswith("." + blocked) for blocked in _DISPOSABLE_EMAIL_DOMAINS
    )


def _is_valid_email_format(normalized: str) -> bool:
    if not normalized or len(normalized) > 254 or normalized.count("@") != 1:
        return False
    local, domain = normalized.split("@", 1)
    if not local or len(local) > 64:
        return False
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return False
    if not _EMAIL_LOCAL_RE.match(local):
        return False
    return _is_valid_domain(domain)


def validate_email(email: str) -> str:
    normalized = normalize_email(email)
    if not _is_valid_email_format(normalized):
        raise AuthenticationError(
            "enter a valid email address", code="invalid_email", status_code=400
        )
    domain = normalized.rsplit("@", 1)[1]
    if is_disposable_email_domain(domain):
        raise AuthenticationError(
            "disposable or temporary email addresses are not allowed",
            code="disposable_email",
            status_code=400,
        )
    return normalized


def validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 8:
        raise AuthenticationError(
            "password must be at least 8 characters",
            code="invalid_password",
            status_code=422,
        )
    if len(password) > 1024:
        raise AuthenticationError(
            "password is too long", code="invalid_password", status_code=422
        )
    return password


def hash_password(password: str, *, iterations: int = _PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations, dklen=32
    )
    return (
        f"{_PBKDF2_PREFIX}${iterations}$"
        f"{_b64url_encode(salt)}${_b64url_encode(derived)}"
    )


def verify_password(password: str, password_hash: str) -> bool:
    try:
        scheme, iterations_raw, salt_raw, digest_raw = password_hash.split("$")
        if scheme != _PBKDF2_PREFIX:
            return False
        iterations = int(iterations_raw)
        salt = _b64url_decode(salt_raw)
        expected = _b64url_decode(digest_raw)
    except Exception:
        return False
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        (password or "").encode("utf-8"),
        salt,
        iterations,
        dklen=len(expected),
    )
    return hmac.compare_digest(derived, expected)


def _session_secret_bytes(secret: str | bytes | None) -> bytes:
    if isinstance(secret, bytes):
        return secret
    raw = (secret or os.getenv("SESSION_SECRET", "")).strip()
    if raw:
        return raw.encode("utf-8")
    raise AuthenticationError(
        "session secret is not configured",
        code="server_configuration_error",
        status_code=500,
    )


def sign_session_token(
    user_id: str,
    email: str,
    secret: str | bytes,
    *,
    ttl_seconds: int = 60 * 60 * 24 * 7,
    now: int | None = None,
) -> str:
    issued_at = int(time.time() if now is None else now)
    payload = {
        "sub": str(user_id),
        "email": normalize_email(email),
        "iat": issued_at,
        "exp": issued_at + int(ttl_seconds),
    }
    body = _b64url_encode(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    signature = hmac.new(
        _session_secret_bytes(secret), body.encode("ascii"), hashlib.sha256
    ).digest()
    return f"v1.{body}.{_b64url_encode(signature)}"


def verify_session_token(
    token: str, secret: str | bytes, *, now: int | None = None
) -> dict[str, Any]:
    try:
        version, body, signature_raw = token.split(".")
    except Exception as exc:
        raise AuthenticationError(
            "invalid session token", code="invalid_session", status_code=401
        ) from exc
    if version != "v1" or not body or not signature_raw:
        raise AuthenticationError(
            "invalid session token", code="invalid_session", status_code=401
        )
    expected = hmac.new(
        _session_secret_bytes(secret), body.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        supplied = _b64url_decode(signature_raw)
    except Exception as exc:
        raise AuthenticationError(
            "invalid session token", code="invalid_session", status_code=401
        ) from exc
    if not hmac.compare_digest(expected, supplied):
        raise AuthenticationError(
            "invalid session token", code="invalid_session", status_code=401
        )
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception as exc:
        raise AuthenticationError(
            "invalid session token", code="invalid_session", status_code=401
        ) from exc
    if not isinstance(payload, dict):
        raise AuthenticationError(
            "invalid session token", code="invalid_session", status_code=401
        )
    current = int(time.time() if now is None else now)
    expires = payload.get("exp")
    if not isinstance(expires, (int, float)) or int(expires) <= current:
        raise AuthenticationError(
            "session has expired", code="session_expired", status_code=401
        )
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise AuthenticationError(
            "invalid session token", code="invalid_session", status_code=401
        )
    return payload


@dataclass
class _UserAccount:
    user_id: str
    email: str
    password_hash: str


class AuthService:
    """In-process account registry with PBKDF2 hashing and HMAC session tokens."""

    def __init__(self, settings: Settings) -> None:
        self._lock = threading.RLock()
        self._settings = settings
        self._users_by_email: dict[str, _UserAccount] = {}
        self._users_by_id: dict[str, _UserAccount] = {}
        configured = (
            settings.session_secret or os.getenv("SESSION_SECRET", "")
        ).strip()
        self._session_secret: bytes = (
            configured.encode("utf-8") if configured else os.urandom(32)
        )
        self._ttl_seconds = int(settings.session_ttl_seconds)

    @property
    def session_cookie_secure(self) -> bool:
        return bool(self._settings.session_cookie_secure)

    def register(self, email: str, password: str) -> dict[str, Any]:
        normalized = validate_email(email)
        validate_password(password)
        password_hash = hash_password(password)
        with self._lock:
            if normalized in self._users_by_email:
                raise AuthenticationError(
                    "an account with this email already exists",
                    code="email_in_use",
                    status_code=409,
                )
            user_id = f"usr_{secrets.token_urlsafe(18)}"
            account = _UserAccount(
                user_id=user_id,
                email=normalized,
                password_hash=password_hash,
            )
            self._users_by_email[normalized] = account
            self._users_by_id[user_id] = account
        return self._public_user(account)

    def authenticate(self, email: str, password: str) -> dict[str, Any]:
        normalized = normalize_email(email)
        with self._lock:
            account = self._users_by_email.get(normalized)
        candidate_hash = (
            account.password_hash
            if account
            else hash_password("invalid-password")
        )
        valid = verify_password(password, candidate_hash)
        if account is None or not valid:
            raise AuthenticationError(
                "invalid email or password",
                code="invalid_credentials",
                status_code=401,
            )
        return self._public_user(account)

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            account = self._users_by_id.get(user_id)
        return self._public_user(account) if account else None

    def create_session_token(self, user: dict[str, Any]) -> str:
        return sign_session_token(
            user["user_id"],
            user["email"],
            self._session_secret,
            ttl_seconds=self._ttl_seconds,
        )

    def verify_session_token(self, token: str) -> dict[str, Any]:
        return verify_session_token(token, self._session_secret)

    @staticmethod
    def _public_user(account: _UserAccount) -> dict[str, Any]:
        return {
            "id": account.user_id,
            "user_id": account.user_id,
            "email": account.email,
        }
