from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Defaults keep test/development environments bootable without env vars.
    # Production deployments should override these via environment variables.
    env: str = Field(default="dev", alias="ENV")
    database_url: str = "sqlite:///./baseliner.db"
    baseliner_token_pepper: str = "insecure-test-pepper"
    baseliner_admin_key: str = "test-admin-key"
    service_api_key_pepper: str = "insecure-service-key-pepper"

    # --- Operational readiness ---
    readyz_require_db: bool = True
    readyz_require_alembic: bool = True
    metrics_enabled: bool = False

    # --- CORS (browser UI) ---
    # Comma-separated list of allowed origins for browser-based admin UI.
    # Example: CORS_ALLOWED_ORIGINS=https://baselinerops.com
    cors_allowed_origins: str = (
        "https://baselinerops.com,https://www.baselinerops.com,"
        "http://localhost:5173,http://localhost:3000"
    )
    # If true, allows all origins (not recommended for production).
    cors_allow_all: bool = False

    # Public URL for agents/installers to call back to.
    # If unset, defaults to the incoming request's base URL.
    public_base_url: str | None = None

    # If unset, production should prefer dedicated worker processes over
    # embedding worker loops into every API process.
    run_embedded_workers: bool | None = Field(default=None, alias="RUN_EMBEDDED_WORKERS")
    worker_poll_jitter_seconds: int = Field(default=3, alias="WORKER_POLL_JITTER_SECONDS")

    # --- Database pooling / query safety ---
    database_pool_size: int = Field(default=10, alias="DATABASE_POOL_SIZE")
    database_max_overflow: int = Field(default=20, alias="DATABASE_MAX_OVERFLOW")
    database_pool_timeout_seconds: int = Field(default=30, alias="DATABASE_POOL_TIMEOUT_SECONDS")
    database_pool_recycle_seconds: int = Field(default=1800, alias="DATABASE_POOL_RECYCLE_SECONDS")
    database_statement_timeout_ms: int | None = Field(
        default=None, alias="DATABASE_STATEMENT_TIMEOUT_MS"
    )

    # Filesystem-backed payload directory for generated installer bundles.
    # Relative paths are resolved from the repository root.
    agent_installer_payload_dir: str = Field(
        default="tmp/intune-src", alias="AGENT_INSTALLER_PAYLOAD_DIR"
    )
    # Guardrail for uncompressed payload copied into installer ZIPs.
    agent_installer_payload_max_bytes: int = Field(
        default=100_000_000, alias="AGENT_INSTALLER_PAYLOAD_MAX_BYTES"
    )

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
    # Optional Redis-backed limiter for cross-process consistency.
    rate_limit_redis_url: str | None = None
    rate_limit_redis_prefix: str = "baseliner:rate_limit:"
    rate_limit_redis_socket_timeout_seconds: float = 0.2
    rate_limit_redis_socket_connect_timeout_seconds: float = 0.2

    # If true, reject enrollments when a device_key already exists for the tenant.
    enforce_device_key_uniqueness: bool = False

    # Key for encrypting bulk enroll secrets (Fernet urlsafe base64, 32-byte key).
    # Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    bulk_secret_key: str | None = Field(default=None, alias="BASELINER_BULK_SECRET_KEY")
    # Key for encrypting tenant OIDC client secrets (Fernet urlsafe base64, 32-byte key).
    oidc_secret_key: str | None = Field(default=None, alias="OIDC_SECRET_KEY")
    # Key for encrypting integration provider secrets (Fernet urlsafe base64, 32-byte key).
    integration_secret_key: str | None = Field(default=None, alias="INTEGRATION_SECRET_KEY")
    integration_secret_key_version: str = Field(
        default="v1", alias="INTEGRATION_SECRET_KEY_VERSION"
    )
    # Key for signing Baseliner user sessions (HMAC secret).
    session_secret_key: str = Field(
        default="insecure-test-session-secret", alias="BASELINER_SESSION_SECRET"
    )
    # Allow just-in-time tenant membership provisioning for OIDC users.
    jit_membership_enabled: bool = False

    # --- Webhooks / outbound signals ---
    webhook_worker_enabled: bool = True
    webhook_poll_interval_seconds: int = 10
    webhook_offline_check_interval_seconds: int = 60
    offline_threshold_seconds: int = 3600
    webhook_max_deliveries_per_minute: int = 120
    webhook_batch_size: int = 25
    webhook_request_timeout_seconds: int = 10
    webhook_max_payload_bytes: int = 200_000
    webhook_response_snippet_bytes: int = 2000
    webhook_retry_schedule_seconds: list[int] = Field(
        default_factory=lambda: [60, 300, 900, 3600, 14400]
    )
    allow_insecure_webhooks: bool = Field(default=False, alias="ALLOW_INSECURE_WEBHOOKS")
    webhook_environment: str = Field(default="development", alias="BASELINER_ENVIRONMENT")

    # --- Evidence exports ---
    evidence_item_limit: int = 500
    evidence_log_limit: int = 200
    evidence_log_message_bytes: int = 4000
    report_export_storage_backend: str = Field(
        default="filesystem", alias="REPORT_EXPORT_STORAGE_BACKEND"
    )
    report_export_filesystem_dir: str = Field(
        default="/tmp/baseliner-exports", alias="REPORT_EXPORT_FILESYSTEM_DIR"
    )
    report_export_s3_endpoint: str | None = Field(default=None, alias="REPORT_EXPORT_S3_ENDPOINT")
    report_export_s3_region: str = Field(default="us-sea-1", alias="REPORT_EXPORT_S3_REGION")
    report_export_s3_bucket: str | None = Field(default=None, alias="REPORT_EXPORT_S3_BUCKET")
    report_export_s3_prefix: str = Field(default="reports", alias="REPORT_EXPORT_S3_PREFIX")
    report_export_s3_access_key_id: str | None = Field(
        default=None, alias="REPORT_EXPORT_S3_ACCESS_KEY_ID"
    )
    report_export_s3_secret_access_key: str | None = Field(
        default=None, alias="REPORT_EXPORT_S3_SECRET_ACCESS_KEY"
    )
    report_export_presign_ttl_seconds: int = Field(
        default=300, alias="REPORT_EXPORT_PRESIGN_TTL_SECONDS"
    )
    report_export_retention_days: int = Field(default=90, alias="REPORT_EXPORT_RETENTION_DAYS")
    report_cache_ttl_seconds: int = Field(default=600, alias="REPORT_CACHE_TTL_SECONDS")
    run_detail_preview_items_limit: int = Field(default=100, alias="RUN_DETAIL_PREVIEW_ITEMS_LIMIT")
    run_detail_preview_logs_limit: int = Field(default=200, alias="RUN_DETAIL_PREVIEW_LOGS_LIMIT")
    run_detail_items_page_limit_max: int = Field(
        default=500, alias="RUN_DETAIL_ITEMS_PAGE_LIMIT_MAX"
    )
    run_detail_logs_page_limit_max: int = Field(default=500, alias="RUN_DETAIL_LOGS_PAGE_LIMIT_MAX")
    admin_log_stream_max_connections_global: int = Field(
        default=100, alias="ADMIN_LOG_STREAM_MAX_CONNECTIONS_GLOBAL"
    )
    admin_log_stream_max_connections_per_tenant: int = Field(
        default=10, alias="ADMIN_LOG_STREAM_MAX_CONNECTIONS_PER_TENANT"
    )
    admin_log_stream_max_session_seconds: int = Field(
        default=300, alias="ADMIN_LOG_STREAM_MAX_SESSION_SECONDS"
    )
    admin_log_stream_heartbeat_seconds: int = Field(
        default=15, alias="ADMIN_LOG_STREAM_HEARTBEAT_SECONDS"
    )
    admin_log_stream_batch_limit_max: int = Field(
        default=200, alias="ADMIN_LOG_STREAM_BATCH_LIMIT_MAX"
    )

    # --- Compliance jobs worker ---
    compliance_worker_enabled: bool = True
    compliance_worker_poll_interval_seconds: int = 5
    compliance_worker_batch_size: int = 4
    compliance_reporting_daily_enabled: bool = True
    compliance_reporting_backfill_days: int = 30
    compliance_reporting_max_enqueues_per_cycle: int = 4
    integration_worker_enabled: bool = True
    integration_worker_poll_interval_seconds: int = 15
    integration_worker_batch_size: int = 2
    integration_worker_schedule_enabled: bool = True
    integration_worker_schedule_interval_seconds: int = 1800
    integration_worker_schedule_jitter_seconds: int = 120
    integration_worker_schedule_max_enqueues_per_cycle: int = 10
    integration_worker_max_job_runtime_seconds: int = 900
    integration_worker_max_attempts: int = 4
    integration_worker_retry_schedule_seconds: list[int] = Field(
        default_factory=lambda: [60, 180, 600]
    )
    integration_worker_m365_page_limit: int = 200
    integration_worker_m365_timeout_seconds: int = 20
    integration_worker_stub_mode: bool = False
    remediation_worker_enabled: bool = True
    remediation_worker_poll_interval_seconds: int = 20
    remediation_worker_batch_size: int = 8
    remediation_heuristic_window_hours: int = 24
    remediation_heuristic_failure_threshold: int = 3
    remediation_step_timeout_seconds: int = 900
    remediation_scheduler_max_enqueues_per_cycle: int = 100
    dynamic_group_recompute_worker_enabled: bool = True
    dynamic_group_recompute_poll_interval_seconds: int = 60
    dynamic_group_recompute_interval_seconds: int = 900
    dynamic_group_recompute_batch_size: int = 25
    agent_rollout_worker_enabled: bool = True
    agent_rollout_worker_poll_interval_seconds: int = 20
    agent_rollout_worker_batch_size: int = 10
    device_command_worker_enabled: bool = True
    device_command_worker_poll_interval_seconds: int = 15
    device_command_worker_batch_size: int = 200

    # When zero, the runtime chooses a conservative default based on ENV:
    # full fallback in dev/test, bounded fallback in production.
    compliance_reports_max_live_backfill_points: int = Field(
        default=0, alias="COMPLIANCE_REPORTS_MAX_LIVE_BACKFILL_POINTS"
    )

    # --- Global feed sync ---
    feed_base_url: str = Field(
        default="https://feed.baseliner.online/feed/v1", alias="FEED_BASE_URL"
    )
    feed_channel: str = Field(default="stable", alias="FEED_CHANNEL")
    feed_public_key: str | None = Field(default=None, alias="FEED_PUBLIC_KEY")
    feed_sync_interval_seconds: int = Field(default=3600, alias="FEED_SYNC_INTERVAL_SECONDS")
    feed_freeze: bool = Field(default=False, alias="FEED_FREEZE")
    feed_data_dir: str = Field(default="feed_data", alias="FEED_DATA_DIR")

    # --- Policy snapshot cache ---
    policy_cache_ttl_seconds: int = 60
    policy_cache_max_size: int = 5000

    # --- OIDC user authentication ---
    oidc_enabled: bool = False
    oidc_required_for_admin: bool = False
    # If OIDC is enabled, admin-key auth is disabled by default unless explicitly allowed.
    allow_admin_keys_with_oidc: bool = False
    # Explicitly allow admin key fallback when no X-Admin-Key is provided.
    allow_oidc_admin_key_fallback: bool = False
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    oidc_discovery_url: str | None = None
    # Header used to select a tenant when a user has multiple memberships.
    oidc_tenant_header: str = "X-Baseliner-Tenant"
    # JWKS/discovery cache TTL (seconds).
    oidc_jwks_cache_seconds: int = 3600
    oidc_clock_skew_seconds: int = 60
    oidc_session_ttl_seconds: int = 3600
    # OIDC superadmin configuration: comma-separated group names or the OIDC claim name
    # containing groups that should be granted superadmin scope.
    # Example: OIDC_SUPERADMIN_GROUPS=admin,superusers or OIDC_SUPERADMIN_CLAIM=realm_access.roles
    oidc_superadmin_groups: str | None = Field(default=None, alias="OIDC_SUPERADMIN_GROUPS")
    oidc_superadmin_claim: str | None = Field(default=None, alias="OIDC_SUPERADMIN_CLAIM")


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
    storage_backend = str(s.report_export_storage_backend or "filesystem").strip().lower()
    if storage_backend not in {"filesystem", "s3"}:
        raise RuntimeError("REPORT_EXPORT_STORAGE_BACKEND must be either 'filesystem' or 's3'.")
    if storage_backend == "s3":
        if not (s.report_export_s3_bucket or "").strip():
            raise RuntimeError("REPORT_EXPORT_S3_BUCKET is required when backend is s3.")
        if not (s.report_export_s3_endpoint or "").strip():
            raise RuntimeError("REPORT_EXPORT_S3_ENDPOINT is required when backend is s3.")
        if not (s.report_export_s3_access_key_id or "").strip():
            raise RuntimeError("REPORT_EXPORT_S3_ACCESS_KEY_ID is required when backend is s3.")
        if not (s.report_export_s3_secret_access_key or "").strip():
            raise RuntimeError("REPORT_EXPORT_S3_SECRET_ACCESS_KEY is required when backend is s3.")
    if s.report_export_presign_ttl_seconds < 30:
        raise RuntimeError("REPORT_EXPORT_PRESIGN_TTL_SECONDS must be >= 30.")
    if s.report_export_retention_days < 1:
        raise RuntimeError("REPORT_EXPORT_RETENTION_DAYS must be >= 1.")
    if s.admin_log_stream_max_connections_global < 1:
        raise RuntimeError("ADMIN_LOG_STREAM_MAX_CONNECTIONS_GLOBAL must be >= 1.")
    if s.admin_log_stream_max_connections_per_tenant < 1:
        raise RuntimeError("ADMIN_LOG_STREAM_MAX_CONNECTIONS_PER_TENANT must be >= 1.")
    if s.admin_log_stream_max_session_seconds < 15:
        raise RuntimeError("ADMIN_LOG_STREAM_MAX_SESSION_SECONDS must be >= 15.")
    if s.admin_log_stream_heartbeat_seconds < 5:
        raise RuntimeError("ADMIN_LOG_STREAM_HEARTBEAT_SECONDS must be >= 5.")
    if s.admin_log_stream_batch_limit_max < 1:
        raise RuntimeError("ADMIN_LOG_STREAM_BATCH_LIMIT_MAX must be >= 1.")
    if s.worker_poll_jitter_seconds < 0:
        raise RuntimeError("WORKER_POLL_JITTER_SECONDS must be >= 0.")

    env_value = s.env.lower()
    is_prod = env_value not in {"dev", "development", "test", "ci", "local"}
    if is_prod:
        insecure_values = {
            "",
            "change-me-too",
            "change-me-to-a-long-random-string",
            "insecure-test-pepper",
            "insecure-service-key-pepper",
            "test-admin-key",
            "insecure-test-session-secret",
        }
        if s.database_url.startswith("sqlite"):
            raise RuntimeError(
                "Production deployments must configure DATABASE_URL (sqlite is not allowed)."
            )
        if s.baseliner_admin_key in insecure_values:
            raise RuntimeError("BASELINER_ADMIN_KEY is unset or insecure. Set a strong admin key.")
        if s.baseliner_token_pepper in insecure_values:
            raise RuntimeError(
                "BASELINER_TOKEN_PEPPER is unset or insecure. Set a strong random value."
            )
        if s.service_api_key_pepper in insecure_values:
            raise RuntimeError(
                "SERVICE_API_KEY_PEPPER is unset or insecure. Set a strong random value."
            )
        if s.session_secret_key in insecure_values:
            raise RuntimeError(
                "BASELINER_SESSION_SECRET is unset or insecure. Set a strong random value."
            )
    if s.integration_secret_key is not None:
        value = s.integration_secret_key.strip()
        if not value:
            raise RuntimeError("INTEGRATION_SECRET_KEY must not be empty when set.")
        try:
            from cryptography.fernet import Fernet

            Fernet(value.encode("utf-8"))
        except Exception as exc:
            raise RuntimeError(
                "INTEGRATION_SECRET_KEY must be a valid Fernet key."
            ) from exc
    if not (s.integration_secret_key_version or "").strip():
        raise RuntimeError("INTEGRATION_SECRET_KEY_VERSION must be non-empty.")


settings = Settings()
_validate_settings(settings)
