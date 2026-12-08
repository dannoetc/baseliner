from __future__ import annotations

import pytest
from baseliner_control_plane.config import load_settings
from baseliner_control_plane.provisioning import ProvisioningExecutor


def test_load_settings_reads_admin_key_from_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    secret_path = tmp_path / "control_admin_key"
    secret_path.write_text("secret-admin-key\n", encoding="utf-8")
    monkeypatch.delenv("CONTROL_ADMIN_KEY", raising=False)
    monkeypatch.setenv("CONTROL_ADMIN_KEY_FILE", str(secret_path))
    monkeypatch.delenv("CONTROL_SESSION_SECRET", raising=False)
    monkeypatch.delenv("CONTROL_SESSION_SECRET_FILE", raising=False)

    settings = load_settings()

    assert settings.control_admin_key == "secret-admin-key"
    assert settings.control_session_secret == "secret-admin-key"


def test_load_settings_reads_feed_private_key_from_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    secret_path = tmp_path / "feed_private_key"
    secret_path.write_text("feed-private-key\n", encoding="utf-8")
    monkeypatch.delenv("CONTROL_FEED_PRIVATE_KEY", raising=False)
    monkeypatch.setenv("CONTROL_FEED_PRIVATE_KEY_FILE", str(secret_path))

    settings = load_settings()

    assert settings.control_feed_private_key == "feed-private-key"


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        (None, "https://id.example.test/realms/control/.well-known/openid-configuration"),
        ("", "https://id.example.test/realms/control/.well-known/openid-configuration"),
        (" ", "https://id.example.test/realms/control/.well-known/openid-configuration"),
        ("https://id.example.test/discovery", "https://id.example.test/discovery"),
    ],
)
def test_oidc_discovery_url_respects_nonblank_override(
    monkeypatch: pytest.MonkeyPatch, override: str | None, expected: str
) -> None:
    monkeypatch.setenv("CONTROL_OIDC_ISSUER", "https://id.example.test/realms/control")
    if override is None:
        monkeypatch.delenv("CONTROL_OIDC_DISCOVERY_URL", raising=False)
    else:
        monkeypatch.setenv("CONTROL_OIDC_DISCOVERY_URL", override)

    assert load_settings().control_oidc_discovery_url == expected


def test_load_settings_rejects_secret_env_and_file_both_set(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    secret_path = tmp_path / "oidc_secret"
    secret_path.write_text("secret-value\n", encoding="utf-8")
    monkeypatch.setenv("CONTROL_OIDC_CLIENT_SECRET", "inline-secret")
    monkeypatch.setenv("CONTROL_OIDC_CLIENT_SECRET_FILE", str(secret_path))

    with pytest.raises(RuntimeError, match="CONTROL_OIDC_CLIENT_SECRET"):
        load_settings()


def test_provisioning_executor_reads_cloudflare_token_from_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    secret_path = tmp_path / "cf_token"
    secret_path.write_text("token-from-file\n", encoding="utf-8")
    monkeypatch.delenv("CONTROL_DNS_CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.setenv("CONTROL_DNS_CLOUDFLARE_API_TOKEN_FILE", str(secret_path))

    executor = ProvisioningExecutor.default()

    assert executor.dns_cloudflare_api_token == "token-from-file"


def test_provisioning_executor_rejects_registry_secret_env_and_file_both_set(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    secret_path = tmp_path / "registry_password"
    secret_path.write_text("password\n", encoding="utf-8")
    monkeypatch.setenv("CONTROL_K8S_REGISTRY_PASSWORD", "inline")
    monkeypatch.setenv("CONTROL_K8S_REGISTRY_PASSWORD_FILE", str(secret_path))

    with pytest.raises(RuntimeError, match="CONTROL_K8S_REGISTRY_PASSWORD"):
        ProvisioningExecutor.default()
