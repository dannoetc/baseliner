from __future__ import annotations

from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken

from baseliner_server.core.config import settings


class IntegrationSecretError(RuntimeError):
    pass


class IntegrationSecretKeyUnavailableError(IntegrationSecretError):
    pass


class IntegrationSecretKeyInvalidError(IntegrationSecretError):
    pass


class IntegrationSecretDecryptionError(IntegrationSecretError):
    pass


@dataclass(frozen=True)
class IntegrationSecretDecryptResult:
    plaintext: str
    key_source: str
    key_version: str | None


def looks_encrypted_secret(value: str | None) -> bool:
    text = str(value or "").strip()
    return text.startswith("gAAAAA")


def _validated_fernet(*, source: str, key: str) -> Fernet:
    try:
        return Fernet(key.encode("utf-8"))
    except Exception as exc:
        raise IntegrationSecretKeyInvalidError(
            f"{source} is configured but is not a valid Fernet key."
        ) from exc


def _candidate_keys() -> list[tuple[str, str, str | None]]:
    keys: list[tuple[str, str, str | None]] = []
    if settings.integration_secret_key:
        keys.append(
            (
                "integration_secret_key",
                settings.integration_secret_key,
                settings.integration_secret_key_version,
            )
        )
    if settings.oidc_secret_key:
        keys.append(("oidc_secret_key", settings.oidc_secret_key, None))
    return keys


def primary_integration_key_metadata() -> tuple[str, str] | None:
    if not settings.integration_secret_key:
        return None
    _validated_fernet(source="INTEGRATION_SECRET_KEY", key=settings.integration_secret_key)
    return ("integration_secret_key", settings.integration_secret_key_version)


def primary_integration_key_required_message() -> str:
    return "Set a valid INTEGRATION_SECRET_KEY before saving or rotating integration secrets."


def decrypt_key_required_message() -> str:
    return (
        "Restore INTEGRATION_SECRET_KEY or the legacy OIDC_SECRET_KEY that originally encrypted "
        "the secret, then re-save or rotate the integration secret."
    )


def encrypt_secret(plaintext: str) -> str:
    key = settings.integration_secret_key or settings.oidc_secret_key
    if not key:
        raise IntegrationSecretKeyUnavailableError(primary_integration_key_required_message())
    fernet = _validated_fernet(
        source=("INTEGRATION_SECRET_KEY" if settings.integration_secret_key else "OIDC_SECRET_KEY"),
        key=key,
    )
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret_with_metadata(enc: str) -> IntegrationSecretDecryptResult:
    keys = _candidate_keys()
    if not keys:
        raise IntegrationSecretKeyUnavailableError(decrypt_key_required_message())

    valid_fernets: list[tuple[str, Fernet, str | None]] = []
    invalid_messages: list[str] = []
    for source, key, version in keys:
        try:
            valid_fernets.append(
                (source, _validated_fernet(source=source.upper(), key=key), version)
            )
        except IntegrationSecretKeyInvalidError as exc:
            invalid_messages.append(str(exc))

    if not valid_fernets:
        detail = "; ".join(invalid_messages) or decrypt_key_required_message()
        raise IntegrationSecretKeyUnavailableError(detail)

    last_exc: Exception | None = None
    for source, fernet, version in valid_fernets:
        try:
            return IntegrationSecretDecryptResult(
                plaintext=fernet.decrypt(enc.encode("utf-8")).decode("utf-8"),
                key_source=source,
                key_version=version,
            )
        except InvalidToken as exc:
            last_exc = exc
            continue
    raise IntegrationSecretDecryptionError(
        "Integration secret decryption failed. " + decrypt_key_required_message()
    ) from last_exc


def decrypt_secret(enc: str) -> str:
    return decrypt_secret_with_metadata(enc).plaintext
