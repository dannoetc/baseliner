from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Defaults keep test/development environments bootable without env vars.
    # Production deployments should override these via environment variables.
    database_url: str = "sqlite:///./baseliner.db"
    baseliner_token_pepper: str = "insecure-test-pepper"
    baseliner_admin_key: str = "test-admin-key"
    service_api_key_pepper: str = "insecure-service-key-pepper"

    # --- CORS (UI hosted separately from API) ---
    # Default allows local dev + the production UI origin.
    # Override with env var CORS_ALLOWED_ORIGINS='["https://example.com", ...]'.
    cors_allowed_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:4173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:4173",
        "http://127.0.0.1:3000",
        "https://baselinerops.com",
        "https://www.baselinerops.com",
    ]
    # If true, allow any origin (use only for debugging).
    cors_allow_all: bool = False

    # --- Operational readiness ---
    readyz_require_db: bool = True
    readyz_require_alembic: bool = True
    metrics_enabled: bool = False

    # --- Request hardening (Issue #23) ---
    # NOTE: These defaults are intentionally conservative and can be tuned via env vars.
    # All sizes are in bytes.
    max_request_body_bytes_default: int = 1_000_000  # ~1MB for most endpoints
    max_request_body_bytes_device_reports: int = 10_000_000  # ~10MB for POST /device/reports

    # Basic in-process rate limit for device report ingestion.
    # This is *not* shared across processes/containers; for stronger guarantees, combine with
    # nginx/edge rate limiting.
    rate_limit_enabled: bool = True
    rate_limit_reports_per_minute: int = 60
    rate_limit_reports_burst: int = 10
    rate_limit_reports_ip_per_minute: int = 60
    rate_limit_reports_ip_burst: int = 10

    # --- OIDC user authentication ---
    oidc_enabled: bool = False
    oidc_required_for_admin: bool = False
    # If OIDC is enabled, admin-key auth is disabled by default unless explicitly allowed.
    allow_admin_keys_with_oidc: bool = False
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    oidc_discovery_url: str | None = None
    # Header used to select a tenant when a user has multiple memberships.
    oidc_tenant_header: str = "X-Baseliner-Tenant"
    # JWKS/discovery cache TTL (seconds).
    oidc_jwks_cache_seconds: int = 3600
    oidc_clock_skew_seconds: int = 60


def _validate_settings(s: Settings) -> None:
    # Fail fast on obviously invalid combinations so we don't silently weaken security.
    if s.oidc_required_for_admin and not s.oidc_enabled:
        raise RuntimeError(
            "OIDC_REQUIRED_FOR_ADMIN is true but OIDC is disabled (OIDC_ENABLED=false)."
        )
    if s.oidc_enabled:
        if not s.oidc_audience:
            raise RuntimeError("OIDC is enabled but OIDC_AUDIENCE is not set.")
        if not (s.oidc_issuer or s.oidc_discovery_url):
            raise RuntimeError(
                "OIDC is enabled but neither OIDC_ISSUER nor OIDC_DISCOVERY_URL is set."
            )


settings = Settings()
_validate_settings(settings)
