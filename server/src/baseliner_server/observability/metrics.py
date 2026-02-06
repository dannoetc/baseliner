from __future__ import annotations

import re
import time
from typing import Iterable

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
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
