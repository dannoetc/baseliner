from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from baseliner_server.core.config import settings


def _get_fernet() -> Fernet:
    if not settings.oidc_secret_key:
        raise RuntimeError("OIDC_SECRET_KEY is not configured")
    return Fernet(settings.oidc_secret_key.encode("utf-8"))


def encrypt_secret(plaintext: str) -> str:
    fernet = _get_fernet()
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(enc: str) -> str:
    fernet = _get_fernet()
    try:
        return fernet.decrypt(enc.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("OIDC secret decryption failed") from exc
