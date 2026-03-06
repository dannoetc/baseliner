import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from baseliner_server import __version__
from baseliner_server.api.metrics import router as metrics_router
from baseliner_server.api.ops import router as ops_router
from baseliner_server.api.public_auth import router as public_auth_router
from baseliner_server.api.v1.router import router as v1_router
from baseliner_server.core.config import settings
from baseliner_server.middleware.correlation import CorrelationIdMiddleware
from baseliner_server.middleware.rate_limit import (
    InMemoryRateLimiter,
    RateLimitConfig,
    RedisRateLimiter,
)
from baseliner_server.middleware.request_id import RequestIdMiddleware
from baseliner_server.middleware.request_size import RequestSizeLimitMiddleware, RequestSizeLimits
from baseliner_server.observability.metrics import HttpMetricsMiddleware
from baseliner_server.services.agent_rollout_worker import AgentRolloutWorker
from baseliner_server.services.compliance_worker import ComplianceJobWorker
from baseliner_server.services.device_command_worker import DeviceCommandWorker
from baseliner_server.services.dynamic_group_worker import DynamicGroupRecomputeWorker
from baseliner_server.services.integration_worker import IntegrationSyncWorker
from baseliner_server.services.remediation_worker import RemediationAutomationWorker
from baseliner_server.services.webhooks import WebhookWorker

logger = logging.getLogger(__name__)


def _embedded_workers_enabled() -> bool:
    if settings.run_embedded_workers is not None:
        return bool(settings.run_embedded_workers)
    return settings.env.lower() in {"dev", "development", "test", "ci", "local"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Best-effort bootstrapping for dev/prod.

    We keep these lightweight and idempotent so a fresh deployment behaves predictably:
      - ensure the default tenant exists
      - ensure a bootstrap admin key row exists for DEFAULT_TENANT_ID
    """

    from baseliner_server.core.bootstrap import ensure_bootstrap_admin_key
    from baseliner_server.core.tenancy import ensure_default_tenant
    from baseliner_server.db.session import SessionLocal

    db = SessionLocal()
    try:
        ensure_default_tenant(db)
        ensure_bootstrap_admin_key(db)
    finally:
        try:
            db.close()
        except Exception:
            pass
    worker: WebhookWorker | None = None
    compliance_worker: ComplianceJobWorker | None = None
    integration_worker: IntegrationSyncWorker | None = None
    remediation_worker: RemediationAutomationWorker | None = None
    dynamic_group_worker: DynamicGroupRecomputeWorker | None = None
    agent_rollout_worker: AgentRolloutWorker | None = None
    device_command_worker: DeviceCommandWorker | None = None
    if _embedded_workers_enabled():
        if settings.webhook_worker_enabled:
            worker = WebhookWorker()
            await worker.start()
        if settings.compliance_worker_enabled:
            compliance_worker = ComplianceJobWorker()
            await compliance_worker.start()
        if settings.integration_worker_enabled:
            integration_worker = IntegrationSyncWorker()
            await integration_worker.start()
        if settings.remediation_worker_enabled:
            remediation_worker = RemediationAutomationWorker()
            await remediation_worker.start()
        if settings.dynamic_group_recompute_worker_enabled:
            dynamic_group_worker = DynamicGroupRecomputeWorker()
            await dynamic_group_worker.start()
        if settings.agent_rollout_worker_enabled:
            agent_rollout_worker = AgentRolloutWorker()
            await agent_rollout_worker.start()
        if settings.device_command_worker_enabled:
            device_command_worker = DeviceCommandWorker()
            await device_command_worker.start()
    else:
        logger.info("Embedded worker loops disabled for API process")

    try:
        yield
    finally:
        if worker is not None:
            await worker.stop()
        if compliance_worker is not None:
            await compliance_worker.stop()
        if integration_worker is not None:
            await integration_worker.stop()
        if remediation_worker is not None:
            await remediation_worker.stop()
        if dynamic_group_worker is not None:
            await dynamic_group_worker.stop()
        if agent_rollout_worker is not None:
            await agent_rollout_worker.stop()
        if device_command_worker is not None:
            await device_command_worker.stop()


app = FastAPI(title="Baseliner API", version=__version__, lifespan=lifespan)


def _cors_origins() -> list[str]:
    if getattr(settings, "cors_allow_all", False):
        return ["*"]
    raw = str(getattr(settings, "cors_allowed_origins", "") or "")
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    return parts


# Enable CORS for browser-based admin UI (agents are not affected).
cors_origins = _cors_origins()
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,  # optional - set if you need cookies/credentials
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "X-Admin-Key",
            "X-Tenant-ID",
            "X-Baseliner-Tenant",  # or whatever OIDC_TENANT_HEADER is set to
            "Content-Type",
            "Authorization",
            "X-Requested-With",
            "Accept",
        ],
        expose_headers=["Content-Length", "Content-Type"],
    )


# Fail fast on obvious OIDC misconfiguration.
if settings.oidc_required_for_admin and not settings.oidc_enabled:
    raise RuntimeError("OIDC_REQUIRED_FOR_ADMIN requires OIDC_ENABLED")
if settings.oidc_enabled:
    if not settings.oidc_audience:
        raise RuntimeError("OIDC_ENABLED requires OIDC_AUDIENCE")
    if not (settings.oidc_issuer or settings.oidc_discovery_url):
        raise RuntimeError("OIDC_ENABLED requires OIDC_ISSUER or OIDC_DISCOVERY_URL")
    if not settings.oidc_tenant_header.strip():
        raise RuntimeError("OIDC_TENANT_HEADER must be non-empty")


# --- Request hardening (Issue #23) ---
# Configurable via env vars (see `baseliner_server.core.config.Settings`).
app.state.request_size_limits = RequestSizeLimits(
    default_max_bytes=settings.max_request_body_bytes_default,
    device_reports_max_bytes=settings.max_request_body_bytes_device_reports,
)
app.state.rate_limit_config = RateLimitConfig(
    enabled=settings.rate_limit_enabled,
    reports_per_minute=settings.rate_limit_reports_per_minute,
    reports_burst=settings.rate_limit_reports_burst,
    reports_ip_per_minute=settings.rate_limit_reports_ip_per_minute,
    reports_ip_burst=settings.rate_limit_reports_ip_burst,
)
if settings.rate_limit_redis_url:
    app.state.rate_limiter = RedisRateLimiter.from_url(
        settings.rate_limit_redis_url,
        prefix=settings.rate_limit_redis_prefix,
        socket_timeout_seconds=settings.rate_limit_redis_socket_timeout_seconds,
        socket_connect_timeout_seconds=settings.rate_limit_redis_socket_connect_timeout_seconds,
    )
else:
    app.state.rate_limiter = InMemoryRateLimiter()

# Reject oversized bodies early (streaming-safe).
app.add_middleware(RequestSizeLimitMiddleware)
app.add_middleware(HttpMetricsMiddleware)
app.add_middleware(RequestIdMiddleware)

# Propagate/echo X-Correlation-ID so operators can trace agent logs <-> server logs.
# Added last so it wraps all other middleware and echoes the header on 413/429 responses.
app.add_middleware(CorrelationIdMiddleware, log_requests=True)


if settings.metrics_enabled:
    app.include_router(metrics_router)
app.include_router(ops_router)
app.include_router(public_auth_router)


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(v1_router)
