from __future__ import annotations

import base64
import hashlib
import os
import threading
from typing import Any, Callable

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


SENSITIVE_FIELDS = ("description", "merchant", "reference")
CIPHERTEXT_PREFIX = "enc:v1:"
_NONCE_BYTES = 12
_HKDF_SALT = b"fraudshield-ai-field-encryption-salt-v1"

# Ephemeral fallback for local development and tests when no master key is set.
_EPHEMERAL_MASTER_KEY = os.urandom(32)
_DEFAULT_ENCRYPTOR_LOCK = threading.Lock()
_DEFAULT_ENCRYPTOR: "FieldEncryptor | None" = None
_DEFAULT_ENCRYPTOR_ENV_VALUE: str | None = None


class EncryptionError(Exception):
    """Raised when ciphertext cannot be authenticated or decrypted."""


def _decode_master_key(raw: str) -> bytes:
    candidate = raw.strip()
    if len(candidate) == 64:
        try:
            return bytes.fromhex(candidate)
        except ValueError:
            pass
    padded = candidate + "=" * (-len(candidate) % 4)
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            decoded = decoder(padded)
        except Exception:
            continue
        if len(decoded) == 32:
            return decoded
    return hashlib.sha256(candidate.encode("utf-8")).digest()


def get_master_key() -> bytes:
    raw = os.getenv("ENCRYPTION_MASTER_KEY", "").strip()
    if raw:
        return _decode_master_key(raw)
    return _EPHEMERAL_MASTER_KEY


def derive_user_key(master_key: bytes, user_id: str) -> bytes:
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_HKDF_SALT,
        info=f"fraudshield-ai:user:{user_id}".encode("utf-8"),
    )
    return hkdf.derive(master_key)


class FieldEncryptor:
    """AES-256-GCM field-level encryption with per-user HKDF-SHA256 keys."""

    def __init__(self, master_key: bytes | str | None = None) -> None:
        if master_key is None:
            self._master_key = get_master_key()
        elif isinstance(master_key, str):
            self._master_key = _decode_master_key(master_key)
        else:
            self._master_key = bytes(master_key)
            if len(self._master_key) != 32:
                self._master_key = hashlib.sha256(self._master_key).digest()
        self._key_cache: dict[str, bytes] = {}
        self._lock = threading.RLock()

    def user_key(self, user_id: str) -> bytes:
        cache_key = str(user_id)
        with self._lock:
            cached = self._key_cache.get(cache_key)
            if cached is None:
                cached = derive_user_key(self._master_key, cache_key)
                self._key_cache[cache_key] = cached
            return cached

    def encrypt_value(self, value: str, user_id: str, field: str = "value") -> str:
        if value is None:
            return value
        text = value if isinstance(value, str) else str(value)
        if text.startswith(CIPHERTEXT_PREFIX):
            return text
        nonce = os.urandom(_NONCE_BYTES)
        aad = f"{user_id}:{field}".encode("utf-8")
        ciphertext = AESGCM(self.user_key(user_id)).encrypt(
            nonce, text.encode("utf-8"), aad
        )
        encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return f"{CIPHERTEXT_PREFIX}{encoded}"

    def decrypt_value(self, value: str, user_id: str, field: str = "value") -> str:
        if not isinstance(value, str) or not value.startswith(CIPHERTEXT_PREFIX):
            return value
        try:
            raw = base64.urlsafe_b64decode(value[len(CIPHERTEXT_PREFIX) :])
        except Exception as exc:
            raise EncryptionError("invalid ciphertext encoding") from exc
        if len(raw) <= _NONCE_BYTES:
            raise EncryptionError("ciphertext is too short")
        nonce = raw[:_NONCE_BYTES]
        ciphertext = raw[_NONCE_BYTES:]
        aad = f"{user_id}:{field}".encode("utf-8")
        try:
            plaintext = AESGCM(self.user_key(user_id)).decrypt(
                nonce, ciphertext, aad
            )
        except Exception as exc:
            raise EncryptionError(
                "ciphertext authentication failed for this user/field"
            ) from exc
        return plaintext.decode("utf-8")

    def _transform(
        self,
        data: Any,
        user_id: str,
        fn: Callable[[str, str], str],
    ) -> Any:
        if isinstance(data, dict):
            result: dict[str, Any] = {}
            for key, value in data.items():
                if key in SENSITIVE_FIELDS and isinstance(value, str):
                    result[key] = fn(value, key)
                else:
                    result[key] = self._transform(value, user_id, fn)
            return result
        if isinstance(data, list):
            return [self._transform(item, user_id, fn) for item in data]
        if isinstance(data, tuple):
            return tuple(self._transform(item, user_id, fn) for item in data)
        return data

    def encrypt_record(self, user_id: str, record: dict[str, Any]) -> dict[str, Any]:
        return self._transform(
            record,
            user_id,
            lambda value, field: self.encrypt_value(value, user_id, field),
        )

    def decrypt_record(self, user_id: str, record: dict[str, Any]) -> dict[str, Any]:
        return self._transform(
            record,
            user_id,
            lambda value, field: self.decrypt_value(value, user_id, field),
        )

    def encrypt_data(self, user_id: str, data: Any) -> Any:
        return self._transform(
            data,
            user_id,
            lambda value, field: self.encrypt_value(value, user_id, field),
        )

    def decrypt_data(self, user_id: str, data: Any) -> Any:
        return self._transform(
            data,
            user_id,
            lambda value, field: self.decrypt_value(value, user_id, field),
        )


def get_default_encryptor() -> FieldEncryptor:
    global _DEFAULT_ENCRYPTOR, _DEFAULT_ENCRYPTOR_ENV_VALUE
    env_value = os.getenv("ENCRYPTION_MASTER_KEY", "").strip()
    with _DEFAULT_ENCRYPTOR_LOCK:
        if (
            _DEFAULT_ENCRYPTOR is None
            or _DEFAULT_ENCRYPTOR_ENV_VALUE != env_value
        ):
            _DEFAULT_ENCRYPTOR = FieldEncryptor(env_value or None)
            _DEFAULT_ENCRYPTOR_ENV_VALUE = env_value
        return _DEFAULT_ENCRYPTOR


def encrypt_field(
    value: str,
    user_id: str,
    field: str = "value",
    *,
    encryptor: FieldEncryptor | None = None,
) -> str:
    return (encryptor or get_default_encryptor()).encrypt_value(
        value, user_id, field
    )


def decrypt_field(
    value: str,
    user_id: str,
    field: str = "value",
    *,
    encryptor: FieldEncryptor | None = None,
) -> str:
    return (encryptor or get_default_encryptor()).decrypt_value(
        value, user_id, field
    )


__all__ = [
    "CIPHERTEXT_PREFIX",
    "EncryptionError",
    "FieldEncryptor",
    "SENSITIVE_FIELDS",
    "decrypt_field",
    "derive_user_key",
    "encrypt_field",
    "get_default_encryptor",
    "get_master_key",
]
