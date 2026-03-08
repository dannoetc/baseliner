import logging
import os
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
from baseliner_server.middleware.security_headers import SecurityHeadersMiddleware
from baseliner_server.observability.metrics import HttpMetricsMiddleware
from baseliner_server.services.log_streams import LogTailStreamRegistry
from baseliner_server.services.worker_runtime import (
    bootstrap_runtime_state,
    build_workers,
    start_workers,
    stop_workers,
)

logger = logging.getLogger(__name__)


def _embedded_workers_enabled() -> bool:
    if settings.run_embedded_workers is not None:
        return bool(settings.run_embedded_workers)
    return settings.env.lower() in {"dev", "development", "test", "ci", "local"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Best-effort bootstrapping for dev/prod.

    We keep these lightweight and idempotent so a fresh deployment behaves predictably:
      - ensure the default tenant exists
      - ensure a bootstrap admin key row exists for DEFAULT_TENANT_ID
    """

    bootstrap_runtime_state()
    app.state.log_tail_stream_registry = LogTailStreamRegistry(
        max_global=settings.admin_log_stream_max_connections_global,
        max_per_tenant=settings.admin_log_stream_max_connections_per_tenant,
    )
    embedded_workers: list[tuple[str, object]] = []
    if _embedded_workers_enabled():
        embedded_workers = build_workers()
        await start_workers(embedded_workers)
    else:
        logger.info("Embedded worker loops disabled for API process")

    try:
        yield
    finally:
        if embedded_workers:
            await stop_workers(embedded_workers)


def _bool_env(name: str) -> bool | None:
    raw = os.getenv(name)
    if raw is None:
        return None
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _api_docs_enabled() -> bool:
    explicit = _bool_env("API_DOCS_ENABLED")
    if explicit is not None:
        return explicit
    return settings.env.lower() in {"dev", "development", "test", "ci", "local"}


def _cors_origins() -> list[str]:
    if getattr(settings, "cors_allow_all", False):
        return ["*"]
    raw = str(getattr(settings, "cors_allowed_origins", "") or "")
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    return parts


def create_app() -> FastAPI:
    docs_enabled = _api_docs_enabled()
    app = FastAPI(
        title="Baseliner API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
    )

    # Enable CORS for browser-based admin UI (agents are not affected).
    cors_origins = _cors_origins()
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "X-Admin-Key",
                "X-Tenant-ID",
                "X-Baseliner-Tenant",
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

    app.add_middleware(RequestSizeLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(HttpMetricsMiddleware)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(CorrelationIdMiddleware, log_requests=True)

    if settings.metrics_enabled:
        app.include_router(metrics_router)
    app.include_router(ops_router)
    app.include_router(public_auth_router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.include_router(v1_router)
    return app


app = create_app()
