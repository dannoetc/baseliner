from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    control_admin_key: str
    app_name: str
    environment: str
    region: str
    base_domain: str
    database_url: str
    cors_origins: tuple[str, ...]
    api_tokens_enabled: bool
    placement_policy: str
    placement_headroom_slots: int
    node_stale_heartbeat_seconds: int
    seed_fixtures: bool
    provision_async_enabled: bool
    provision_running_timeout_seconds: int
    provision_reaper_interval_seconds: int
    provision_retry_max_attempts: int
    provision_retry_backoff_seconds: int
    bootstrap_node_auto_register: bool
    bootstrap_node_name: str
    bootstrap_node_address: str
    bootstrap_node_region: str
    bootstrap_node_max_instances: int
    control_session_secret: str
    control_session_ttl_seconds: int
    control_session_cookie_secure: bool
    control_oidc_enabled: bool
    control_oidc_issuer: str
    control_oidc_discovery_url: str
    control_oidc_client_id: str
    control_oidc_client_secret: str
    control_oidc_redirect_uri: str
    control_oidc_scopes: tuple[str, ...]
    control_oidc_timeout_seconds: int
    control_public_api_base_url: str
    control_action_mode: str
    control_tenant_admin_key: str
    control_tenant_api_timeout_seconds: int
    control_tenant_api_verify_tls: bool
    control_tenant_api_origin: str
    control_integrations_stub_mode: bool
    control_feed_public_base_url: str
    control_feed_local_export_dir: str
    control_feed_private_key: str
    control_feed_gcs_bucket: str
    control_feed_gcs_prefix: str
    control_feed_gcs_project: str
    control_feed_gcs_impersonate_service_account: str


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _read_secret_env(name: str, default: str = "") -> str:
    raw_value = os.getenv(name)
    file_path = os.getenv(f"{name}_FILE")
    if raw_value is not None and file_path:
        raise RuntimeError(f"Set either {name} or {name}_FILE, not both")
    if raw_value is not None:
        return raw_value.strip()
    if file_path:
        try:
            with open(file_path, encoding="utf-8") as handle:
                return handle.read().strip()
        except OSError as exc:
            raise RuntimeError(f"Unable to read {name}_FILE at {file_path}: {exc}") from exc
    return default


def load_settings() -> Settings:
    origins = tuple(
        origin.strip()
        for origin in os.getenv("CONTROL_CORS_ORIGINS", "http://localhost:5174").split(",")
        if origin.strip()
    )
    keycloak_domain = os.getenv("KEYCLOAK_DOMAIN", "keycloak.baseliner.online").strip()
    oidc_issuer = os.getenv(
        "CONTROL_OIDC_ISSUER", f"https://{keycloak_domain}/realms/baseliner-control"
    ).strip()
    oidc_discovery_url = (
        os.getenv("CONTROL_OIDC_DISCOVERY_URL", "").strip()
        or f"{oidc_issuer.rstrip('/')}/.well-known/openid-configuration"
    )
    control_ui_domain = os.getenv("BASELINER_UI_DOMAIN", "baseliner.online").strip()
    oidc_redirect_uri = os.getenv(
        "CONTROL_OIDC_REDIRECT_URI", f"https://{control_ui_domain}/api/auth/callback"
    ).strip()
    oidc_scopes = tuple(
        item.strip()
        for item in os.getenv("CONTROL_OIDC_SCOPES", "openid profile email").split()
        if item.strip()
    )
    control_public_api_base_url = (
        os.getenv("CONTROL_PUBLIC_API_BASE_URL")
        or ((os.getenv("BASE_URL", f"https://{control_ui_domain}").rstrip("/")) + "/api")
    ).strip()
    control_feed_public_base_url = os.getenv(
        "CONTROL_FEED_BASE_URL", "https://feed.baseliner.online/feed/v1"
    ).strip()
    control_feed_local_export_dir = os.getenv(
        "CONTROL_FEED_LOCAL_EXPORT_DIR", "/app/feed-data"
    ).strip()
    control_feed_private_key = _read_secret_env("CONTROL_FEED_PRIVATE_KEY", "")
    control_admin_key = _read_secret_env("CONTROL_ADMIN_KEY", "change-me-control")
    control_session_secret = _read_secret_env("CONTROL_SESSION_SECRET", "")
    control_oidc_client_secret = _read_secret_env("CONTROL_OIDC_CLIENT_SECRET", "")
    control_tenant_admin_key = (
        _read_secret_env("CONTROL_TENANT_ADMIN_KEY", "")
        or _read_secret_env("CONTROL_K8S_BASELINER_ADMIN_KEY", "")
        or control_admin_key
    )
    return Settings(
        control_admin_key=control_admin_key,
        app_name=os.getenv("CONTROL_APP_NAME", "Baseliner Control Plane"),
        environment=os.getenv("CONTROL_ENVIRONMENT", "production"),
        region=os.getenv("CONTROL_REGION", "us-east-1"),
        base_domain=os.getenv("CONTROL_BASE_DOMAIN", "baseliner.online"),
        database_url=os.getenv("CONTROL_DATABASE_URL", "sqlite:///./control-plane.db"),
        cors_origins=origins,
        api_tokens_enabled=_as_bool(os.getenv("CONTROL_API_TOKENS", "false")),
        placement_policy=os.getenv("CONTROL_PLACEMENT_POLICY", "binpack"),
        placement_headroom_slots=max(
            0, int(os.getenv("CONTROL_PLACEMENT_HEADROOM_SLOTS", "0") or "0")
        ),
        node_stale_heartbeat_seconds=max(
            30, int(os.getenv("CONTROL_NODE_STALE_HEARTBEAT_SECONDS", "300") or "300")
        ),
        seed_fixtures=_as_bool(os.getenv("CONTROL_SEED_FIXTURES", "false")),
        provision_async_enabled=_as_bool(os.getenv("CONTROL_PROVISION_ASYNC_ENABLED", "true")),
        provision_running_timeout_seconds=max(
            60, int(os.getenv("CONTROL_PROVISION_RUNNING_TIMEOUT_SECONDS", "1800") or "1800")
        ),
        provision_reaper_interval_seconds=max(
            1, int(os.getenv("CONTROL_PROVISION_REAPER_INTERVAL_SECONDS", "10") or "10")
        ),
        provision_retry_max_attempts=max(
            1, int(os.getenv("CONTROL_PROVISION_RETRY_MAX_ATTEMPTS", "3") or "3")
        ),
        provision_retry_backoff_seconds=max(
            1, int(os.getenv("CONTROL_PROVISION_RETRY_BACKOFF_SECONDS", "2") or "2")
        ),
        bootstrap_node_auto_register=_as_bool(
            os.getenv("CONTROL_BOOTSTRAP_NODE_AUTO_REGISTER", "false")
        ),
        bootstrap_node_name=(os.getenv("CONTROL_BOOTSTRAP_NODE_NAME", "k3s-localhost").strip()),
        bootstrap_node_address=(os.getenv("CONTROL_BOOTSTRAP_NODE_ADDRESS", "127.0.0.1").strip()),
        bootstrap_node_region=(
            os.getenv(
                "CONTROL_BOOTSTRAP_NODE_REGION", os.getenv("CONTROL_REGION", "us-east-1")
            ).strip()
        ),
        bootstrap_node_max_instances=max(
            1, int(os.getenv("CONTROL_BOOTSTRAP_NODE_MAX_INSTANCES", "200") or "200")
        ),
        control_session_secret=(control_session_secret or control_admin_key),
        control_session_ttl_seconds=max(
            300, int(os.getenv("CONTROL_SESSION_TTL_SECONDS", "43200") or "43200")
        ),
        control_session_cookie_secure=_as_bool(
            os.getenv("CONTROL_SESSION_COOKIE_SECURE", "true"), default=True
        ),
        control_oidc_enabled=_as_bool(os.getenv("CONTROL_OIDC_ENABLED", "false")),
        control_oidc_issuer=oidc_issuer,
        control_oidc_discovery_url=oidc_discovery_url,
        control_oidc_client_id=os.getenv("CONTROL_OIDC_CLIENT_ID", "control-ui").strip(),
        control_oidc_client_secret=control_oidc_client_secret,
        control_oidc_redirect_uri=oidc_redirect_uri,
        control_oidc_scopes=oidc_scopes,
        control_oidc_timeout_seconds=max(
            1, int(os.getenv("CONTROL_OIDC_TIMEOUT_SECONDS", "10") or "10")
        ),
        control_public_api_base_url=control_public_api_base_url,
        control_action_mode=(os.getenv("CONTROL_ACTION_MODE", "state").strip().lower() or "state"),
        control_tenant_admin_key=control_tenant_admin_key,
        control_tenant_api_timeout_seconds=max(
            1, int(os.getenv("CONTROL_TENANT_API_TIMEOUT_SECONDS", "10") or "10")
        ),
        control_tenant_api_verify_tls=_as_bool(
            os.getenv("CONTROL_TENANT_API_VERIFY_TLS", "true"), default=True
        ),
        control_tenant_api_origin=(os.getenv("CONTROL_TENANT_API_ORIGIN", "").strip()),
        control_integrations_stub_mode=_as_bool(
            os.getenv("CONTROL_INTEGRATIONS_STUB_MODE", "true"), default=True
        ),
        control_feed_public_base_url=control_feed_public_base_url,
        control_feed_local_export_dir=control_feed_local_export_dir,
        control_feed_private_key=control_feed_private_key,
        control_feed_gcs_bucket=os.getenv("CONTROL_FEED_GCS_BUCKET", "").strip(),
        control_feed_gcs_prefix=os.getenv("CONTROL_FEED_GCS_PREFIX", "").strip(),
        control_feed_gcs_project=os.getenv("CONTROL_FEED_GCS_PROJECT", "").strip(),
        control_feed_gcs_impersonate_service_account=os.getenv(
            "CONTROL_FEED_GCS_IMPERSONATE_SERVICE_ACCOUNT", ""
        ).strip(),
    )
