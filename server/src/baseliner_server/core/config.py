from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Defaults keep test/development environments bootable without env vars.
    # Production deployments should override these via environment variables.
    database_url: str = "sqlite:///./baseliner.db"
    baseliner_token_pepper: str = "insecure-test-pepper"
    baseliner_admin_key: str = "test-admin-key"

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
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    oidc_tenant_header: str = "X-Baseliner-Tenant"
    oidc_jwks_cache_seconds: int = 3600

    def validate_oidc_config(self) -> None:
        if not self.oidc_enabled:
            return

        missing: list[str] = []
        if not self.oidc_issuer:
            missing.append("OIDC_ISSUER")
        if not self.oidc_audience:
            missing.append("OIDC_AUDIENCE")

        if missing:
            joined = ", ".join(missing)
            raise RuntimeError("OIDC enabled but missing required configuration: " + joined)


settings = Settings()
