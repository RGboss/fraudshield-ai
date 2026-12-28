from __future__ import annotations

from typing import Any, Callable

from .config import Settings


class AuthenticationError(Exception):
    """Raised when a request cannot be authenticated."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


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
