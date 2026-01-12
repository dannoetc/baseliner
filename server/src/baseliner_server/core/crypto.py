from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from baseliner_server.core.config import settings


def _get_fernet() -> Fernet:
    if not settings.bulk_secret_key:
        raise RuntimeError("BASELINER_BULK_SECRET_KEY is not configured")
    return Fernet(settings.bulk_secret_key.encode("utf-8"))


def encrypt_secret(plaintext: str) -> str:
    fernet = _get_fernet()
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(enc: str) -> str:
    fernet = _get_fernet()
    try:
        return fernet.decrypt(enc.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Bulk secret decryption failed") from exc
