from __future__ import annotations

import re
import time
from typing import Iterable

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from starlette.requests import Request

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
)


# --- HTTP metrics ---
http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    labelnames=["method", "path", "status"],
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    labelnames=["method", "path", "status"],
)


# --- Domain metrics ---
enroll_attempts_total = Counter(
    "enroll_attempts_total",
    "Enroll attempts",
    labelnames=["outcome", "reason"],
)

device_auth_attempts_total = Counter(
    "device_auth_attempts_total",
    "Device authentication attempts",
    labelnames=["outcome", "reason"],
)

report_ingest_total = Counter(
    "report_ingest_total",
    "Device report ingests",
    labelnames=["outcome", "reason"],
)

feed_sync_total = Counter(
    "feed_sync_total",
    "Feed sync attempts",
    labelnames=["outcome"],
)

integration_sync_jobs_total = Counter(
    "integration_sync_jobs_total",
    "Integration sync jobs processed",
    labelnames=["outcome", "provider", "trigger"],
)

integration_worker_batches_total = Counter(
    "integration_worker_batches_total",
    "Integration worker polling batches",
    labelnames=["outcome"],
)

integration_worker_queue_depth = Gauge(
    "integration_worker_queue_depth",
    "Integration sync queue depth",
    labelnames=["status"],
)

background_worker_cycles_total = Counter(
    "background_worker_cycles_total",
    "Background worker polling cycles",
    labelnames=["worker", "outcome"],
)

background_workers_active = Gauge(
    "background_workers_active",
    "Background worker active state",
    labelnames=["worker"],
)

admin_log_streams_active = Gauge(
    "admin_log_streams_active",
    "Active admin live log streams",
)

admin_log_stream_events_total = Counter(
    "admin_log_stream_events_total",
    "Admin live log stream lifecycle events",
    labelnames=["outcome", "reason"],
)

admin_log_stream_session_duration_seconds = Histogram(
    "admin_log_stream_session_duration_seconds",
    "Admin live log stream session duration in seconds",
    labelnames=["reason"],
)

device_command_queue_depth = Gauge(
    "device_command_queue_depth",
    "Device command queue depth by state",
    labelnames=["state"],
)

device_command_oldest_pending_age_seconds = Gauge(
    "device_command_oldest_pending_age_seconds",
    "Age in seconds of the oldest pending device command",
)

device_command_lease_latency_seconds = Histogram(
    "device_command_lease_latency_seconds",
    "Latency from device command creation to lease in seconds",
)

device_command_completed_total = Counter(
    "device_command_completed_total",
    "Device commands completed by status",
    labelnames=["status"],
)

report_requests_total = Counter(
    "report_requests_total",
    "Report requests by family and source",
    labelnames=["family", "source", "freshness_state", "outcome"],
)

report_request_duration_seconds = Histogram(
    "report_request_duration_seconds",
    "Report request latency in seconds",
    labelnames=["family", "source"],
)


def _coerce_label(value: str, allowed: Iterable[str], *, default: str) -> str:
    value = (value or "").strip().lower()
    return value if value in set(allowed) else default


def record_enroll_attempt(*, outcome: str, reason: str) -> None:
    reason_val = _coerce_label(
        reason,
        allowed=["expired", "revoked", "used", "invalid", "other"],
        default="other",
    )
    outcome_val = _coerce_label(outcome, allowed=["success", "fail"], default="fail")
    enroll_attempts_total.labels(outcome=outcome_val, reason=reason_val).inc()


def record_device_auth_attempt(*, outcome: str, reason: str) -> None:
    reason_val = _coerce_label(reason, allowed=["revoked", "unknown", "other"], default="other")
    outcome_val = _coerce_label(outcome, allowed=["success", "fail"], default="fail")
    device_auth_attempts_total.labels(outcome=outcome_val, reason=reason_val).inc()


def record_report_ingest(*, outcome: str, reason: str) -> None:
    reason_val = _coerce_label(reason, allowed=["validation", "other"], default="other")
    outcome_val = _coerce_label(outcome, allowed=["success", "fail"], default="fail")
    report_ingest_total.labels(outcome=outcome_val, reason=reason_val).inc()


def record_feed_sync(*, outcome: str) -> None:
    outcome_val = _coerce_label(
        outcome,
        allowed=["success", "error", "noop", "skipped"],
        default="error",
    )
    feed_sync_total.labels(outcome=outcome_val).inc()


def record_integration_sync_job(*, outcome: str, provider: str, trigger: str) -> None:
    outcome_val = _coerce_label(
        outcome,
        allowed=["completed", "failed", "reaped"],
        default="failed",
    )
    provider_val = (provider or "unknown").strip().lower() or "unknown"
    trigger_val = (trigger or "unknown").strip().lower() or "unknown"
    integration_sync_jobs_total.labels(
        outcome=outcome_val,
        provider=provider_val,
        trigger=trigger_val,
    ).inc()


def record_integration_worker_batch(*, outcome: str) -> None:
    outcome_val = _coerce_label(
        outcome,
        allowed=["ok", "error", "idle"],
        default="error",
    )
    integration_worker_batches_total.labels(outcome=outcome_val).inc()


def set_integration_worker_queue_depth(*, pending: int, running: int) -> None:
    integration_worker_queue_depth.labels(status="pending").set(max(0, int(pending)))
    integration_worker_queue_depth.labels(status="running").set(max(0, int(running)))


def record_background_worker_cycle(*, worker: str, outcome: str) -> None:
    worker_val = (worker or "unknown").strip().lower() or "unknown"
    outcome_val = _coerce_label(
        outcome,
        allowed=["processed", "idle", "error"],
        default="error",
    )
    background_worker_cycles_total.labels(worker=worker_val, outcome=outcome_val).inc()


def set_background_worker_active(*, worker: str, running: bool) -> None:
    worker_val = (worker or "unknown").strip().lower() or "unknown"
    background_workers_active.labels(worker=worker_val).set(1 if running else 0)


def set_admin_log_streams_active(*, active: int) -> None:
    admin_log_streams_active.set(max(0, int(active)))


def record_admin_log_stream_event(*, outcome: str, reason: str) -> None:
    outcome_val = _coerce_label(
        outcome,
        allowed=["opened", "closed", "rejected"],
        default="closed",
    )
    reason_val = _coerce_label(
        reason,
        allowed=[
            "accepted",
            "client_disconnect",
            "session_limit",
            "error",
            "global_limit",
            "tenant_limit",
        ],
        default="error",
    )
    admin_log_stream_events_total.labels(outcome=outcome_val, reason=reason_val).inc()


def record_admin_log_stream_session(*, reason: str, duration_seconds: float) -> None:
    reason_val = _coerce_label(
        reason,
        allowed=["client_disconnect", "session_limit", "error"],
        default="error",
    )
    admin_log_stream_session_duration_seconds.labels(reason=reason_val).observe(
        max(0.0, float(duration_seconds))
    )


def set_device_command_queue_depth(*, pending: int, leased: int) -> None:
    device_command_queue_depth.labels(state="pending").set(max(0, int(pending)))
    device_command_queue_depth.labels(state="leased").set(max(0, int(leased)))


def set_device_command_oldest_pending_age_seconds(*, age_seconds: int) -> None:
    value = max(0, int(age_seconds))
    metric = device_command_oldest_pending_age_seconds
    try:
        # Normal prometheus Gauge API
        metric.set(value)  # type: ignore[attr-defined]
    except Exception:
        try:
            # Defensive fallback for alternate wrappers/collectors.
            metric.labels().set(value)  # type: ignore[attr-defined]
        except Exception:
            # Metrics must never break command execution paths.
            return


def record_device_command_lease_latency(*, latency_seconds: float) -> None:
    value = max(0.0, float(latency_seconds))
    metric = device_command_lease_latency_seconds
    try:
        metric.observe(value)  # type: ignore[attr-defined]
    except Exception:
        # Metrics must never break command lease processing.
        return


def record_device_command_completion(*, status: str) -> None:
    status_val = _coerce_label(
        status,
        allowed=["succeeded", "failed", "expired", "canceled"],
        default="failed",
    )
    device_command_completed_total.labels(status=status_val).inc()


def record_report_request(
    *,
    family: str,
    source: str,
    freshness_state: str,
    duration_seconds: float,
    outcome: str = "success",
) -> None:
    family_val = (family or "unknown").strip().lower() or "unknown"
    source_val = _coerce_label(
        source,
        allowed=["precomputed", "cached", "live_fallback", "unknown"],
        default="unknown",
    )
    freshness_val = _coerce_label(
        freshness_state,
        allowed=["fresh", "stale", "building", "unknown"],
        default="unknown",
    )
    outcome_val = _coerce_label(outcome, allowed=["success", "error"], default="error")
    report_requests_total.labels(
        family=family_val,
        source=source_val,
        freshness_state=freshness_val,
        outcome=outcome_val,
    ).inc()
    report_request_duration_seconds.labels(family=family_val, source=source_val).observe(
        max(0.0, float(duration_seconds))
    )


def generate_metrics_response() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST


def normalize_path_label(raw_path: str, *, template: str | None = None) -> str:
    path = (template or raw_path or "/").strip() or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]

    parts = []
    for segment in path.split("/"):
        if not segment:
            continue
        if _UUID_RE.match(segment):
            parts.append(":id")
            continue
        if segment.isdigit():
            parts.append(":id")
            continue
        parts.append(segment)

    return "/" + "/".join(parts)


class HttpMetricsRecorder:
    """Helper to track request counters/histograms."""

    def __init__(self, *, method: str, path: str, status: int, duration_seconds: float) -> None:
        self.method = method
        self.path = path
        self.status = status
        self.duration_seconds = max(0.0, duration_seconds)

    def record(self) -> None:
        labels = dict(method=self.method, path=self.path, status=str(self.status))
        http_requests_total.labels(**labels).inc()
        http_request_duration_seconds.labels(**labels).observe(self.duration_seconds)

    @classmethod
    def from_request(cls, request, *, status: int, start_time: float) -> "HttpMetricsRecorder":
        route = request.scope.get("route") if hasattr(request, "scope") else None
        template = None
        try:
            template = getattr(route, "path", None) or getattr(route, "path_format", None)
        except Exception:
            template = None

        path_label = normalize_path_label(request.url.path, template=template)
        duration_seconds = time.perf_counter() - start_time
        return cls(
            method=getattr(request, "method", "").upper() or "UNKNOWN",
            path=path_label,
            status=status,
            duration_seconds=duration_seconds,
        )


class HttpMetricsMiddleware:
    """Middleware that records request counts and latencies."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        # Avoid instrumenting the metrics endpoint itself.
        path = scope.get("path", "")
        if path == "/metrics":
            await self.app(scope, receive, send)
            return

        start_time = time.perf_counter()
        status_code = 500

        async def send_wrapper(message):
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status", status_code))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            try:
                request = Request(scope)
                recorder = HttpMetricsRecorder.from_request(
                    request,
                    status=status_code,
                    start_time=start_time,
                )
                recorder.record()
            except Exception:
                pass
