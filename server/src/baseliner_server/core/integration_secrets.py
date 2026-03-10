from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from baseliner_server.core.config import settings


def looks_encrypted_secret(value: str | None) -> bool:
    text = str(value or "").strip()
    return text.startswith("gAAAAA")


def _candidate_keys() -> list[tuple[str, str]]:
    keys: list[tuple[str, str]] = []
    if settings.integration_secret_key:
        keys.append(("INTEGRATION_SECRET_KEY", settings.integration_secret_key))
    if settings.oidc_secret_key:
        keys.append(("OIDC_SECRET_KEY", settings.oidc_secret_key))
    return keys


def _primary_fernet() -> Fernet:
    keys = _candidate_keys()
    if not keys:
        raise RuntimeError(
            "Integration secret key is not configured. Set INTEGRATION_SECRET_KEY "
            "(or OIDC_SECRET_KEY for compatibility)."
        )
    _, key = keys[0]
    return Fernet(key.encode("utf-8"))


def encrypt_secret(plaintext: str) -> str:
    fernet = _primary_fernet()
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(enc: str) -> str:
    keys = _candidate_keys()
    if not keys:
        raise RuntimeError(
            "Integration secret key is not configured. Set INTEGRATION_SECRET_KEY "
            "(or OIDC_SECRET_KEY for compatibility)."
        )

    last_exc: Exception | None = None
    for _, key in keys:
        fernet = Fernet(key.encode("utf-8"))
        try:
            return fernet.decrypt(enc.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            last_exc = exc
            continue
    raise RuntimeError("Integration secret decryption failed") from last_exc
