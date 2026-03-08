from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import random
import secrets
import time
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.core.crypto import decrypt_secret, encrypt_secret
from baseliner_server.db.models import (
    Device,
    DeviceOfflineState,
    DeviceStatus,
    Run,
    WebhookDelivery,
    WebhookDeliveryStatus,
    WebhookEndpoint,
)
from baseliner_server.db.session import SessionLocal
from baseliner_server.services.worker_runtime import record_worker_cycle, wait_for_next_cycle

logger = logging.getLogger(__name__)

WEBHOOK_EVENT_TYPES = [
    "device.offline",
    "run.failed",
    "run.succeeded",
    "drift.detected",
    "remediation.failed",
    "remediation.playbook",
    "policy.changed",
]


class DeliveryDecision(str):
    sent = "sent"
    retry = "retry"
    permanent_failed = "permanent_failed"


@dataclass(frozen=True)
class DeliveryCandidate:
    delivery_id: uuid.UUID
    endpoint_id: uuid.UUID
    tenant_id: uuid.UUID
    event_id: uuid.UUID
    event_type: str
    attempt_count: int
    payload: dict[str, Any]
    endpoint_url: str
    endpoint_headers: dict[str, Any]
    endpoint_secret: str
    endpoint_secret_is_encrypted: bool


class DeliveryRateLimiter:
    def __init__(self, max_per_minute: int) -> None:
        self.max_per_minute = max(1, int(max_per_minute))
        self._timestamps: deque[float] = deque()

    def allow(self) -> bool:
        now = time.monotonic()
        while self._timestamps and now - self._timestamps[0] > 60:
            self._timestamps.popleft()
        if len(self._timestamps) >= self.max_per_minute:
            return False
        self._timestamps.append(now)
        return True


class WebhookWorker:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._worker_name = "webhook"

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="webhook-worker")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stop_event.set()
        await self._task
        self._task = None

    async def _run(self) -> None:
        timeout = httpx.Timeout(settings.webhook_request_timeout_seconds)
        rate_limiter = DeliveryRateLimiter(settings.webhook_max_deliveries_per_minute)
        next_offline_check = time.monotonic()

        async with httpx.AsyncClient(timeout=timeout) as client:
            while not self._stop_event.is_set():
                processed = False
                cycle_error = False
                try:
                    delivered = await _deliver_pending_batch(client, rate_limiter)
                    processed = delivered > 0
                except Exception:
                    logger.exception("Webhook delivery batch failed")
                    record_worker_cycle(self._worker_name, outcome="error")
                    cycle_error = True
                    delivered = 0

                now = time.monotonic()
                if now >= next_offline_check:
                    try:
                        offline_updates = await asyncio.to_thread(_process_offline_devices)
                        processed = processed or offline_updates > 0
                    except Exception:
                        logger.exception("Offline device check failed")
                        record_worker_cycle(self._worker_name, outcome="error")
                        cycle_error = True
                    next_offline_check = now + float(
                        settings.webhook_offline_check_interval_seconds
                    )
                else:
                    offline_updates = 0

                if not cycle_error:
                    if delivered == 0 and offline_updates == 0:
                        record_worker_cycle(self._worker_name, processed=False)
                    else:
                        record_worker_cycle(self._worker_name, processed=processed)

                if await wait_for_next_cycle(
                    self._stop_event,
                    poll_seconds=settings.webhook_poll_interval_seconds,
                ):
                    break


def validate_webhook_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"}:
        raise ValueError("Webhook URL must use http or https")
    if parsed.scheme == "http" and not settings.allow_insecure_webhooks:
        raise ValueError("Webhook URL must use https")
    if not parsed.netloc:
        raise ValueError("Webhook URL must include a hostname")


def validate_event_types(event_types: list[str]) -> None:
    invalid = [e for e in event_types if e not in WEBHOOK_EVENT_TYPES]
    if invalid:
        raise ValueError(f"Unsupported event types: {', '.join(invalid)}")


def generate_secret() -> str:
    return secrets.token_hex(32)


def sign_payload(secret: str, payload: bytes, timestamp: int) -> str:
    signed = str(timestamp).encode("utf-8") + b"." + payload
    return hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()


def verify_signature(secret: str, payload: bytes, timestamp: int, signature_header: str) -> bool:
    if not signature_header or not signature_header.startswith("v1="):
        return False
    provided = signature_header.split("=", 1)[1].strip()
    expected = sign_payload(secret, payload, timestamp)
    return hmac.compare_digest(provided, expected)


def _serialize_payload(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _secret_for_endpoint(endpoint: WebhookEndpoint) -> str:
    if endpoint.secret_is_encrypted:
        return decrypt_secret(endpoint.secret)
    return endpoint.secret


def _prepare_secret_for_storage(secret: str) -> tuple[str, bool]:
    if settings.bulk_secret_key:
        return encrypt_secret(secret), True
    return secret, False


def resolve_base_url(base_url: str | None) -> str:
    if base_url:
        return base_url.rstrip("/")
    return (settings.public_base_url or "").rstrip("/")


def build_run_event_payload(
    *,
    run: Run,
    device: Device,
    event_type: str,
    event_id: uuid.UUID,
    occurred_at: datetime,
    base_url: str | None,
) -> dict[str, Any]:
    policy_snapshot = run.policy_snapshot or {}
    resolved_base = resolve_base_url(base_url)
    run_link = f"{resolved_base}/logs?tab=runs&runId={run.id}" if resolved_base else None
    evidence_link = (
        f"{resolved_base}/api/v1/admin/runs/{run.id}/evidence.json" if resolved_base else None
    )

    return {
        "schema_version": 1,
        "event_id": str(event_id),
        "event_type": event_type,
        "occurred_at": occurred_at.isoformat(),
        "instance_id": resolved_base or "baseliner",
        "environment": settings.webhook_environment,
        "device": {
            "id": str(device.id),
            "device_key": device.device_key,
            "hostname": device.hostname,
            "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None,
            "agent_version": device.agent_version,
        },
        "run": {
            "id": str(run.id),
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "ended_at": run.ended_at.isoformat() if run.ended_at else None,
            "status": getattr(run.status, "value", str(run.status)),
            "kind": getattr(run.kind, "value", str(run.kind)),
            "summary": run.summary or {},
            "correlation_id": run.correlation_id,
            "policy_hash": run.effective_policy_hash
            or policy_snapshot.get("effective_policy_hash"),
            "policy_id": policy_snapshot.get("policy_id"),
            "policy_name": policy_snapshot.get("policy_name"),
        },
        "links": {
            "run": run_link,
            "evidence": evidence_link,
        },
    }


def build_device_event_payload(
    *,
    device: Device,
    event_type: str,
    event_id: uuid.UUID,
    occurred_at: datetime,
    base_url: str | None,
) -> dict[str, Any]:
    resolved_base = resolve_base_url(base_url)
    return {
        "schema_version": 1,
        "event_id": str(event_id),
        "event_type": event_type,
        "occurred_at": occurred_at.isoformat(),
        "instance_id": resolved_base or "baseliner",
        "environment": settings.webhook_environment,
        "device": {
            "id": str(device.id),
            "device_key": device.device_key,
            "hostname": device.hostname,
            "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None,
            "agent_version": device.agent_version,
        },
        "links": {},
    }


def enqueue_webhook_event(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    event_type: str,
    payload: dict[str, Any],
    event_id: uuid.UUID | None = None,
) -> int:
    if event_type not in WEBHOOK_EVENT_TYPES:
        raise ValueError(f"Unsupported event type: {event_type}")

    event_id = event_id or uuid.uuid4()
    payload = {**payload, "event_id": str(event_id), "event_type": event_type}
    payload_bytes = _serialize_payload(payload)
    if len(payload_bytes) > settings.webhook_max_payload_bytes:
        payload["payload_truncated"] = True
        payload_bytes = _serialize_payload(payload)

    payload_hash = hashlib.sha256(payload_bytes).hexdigest()
    now = _utcnow_naive()

    endpoints = list(
        db.execute(
            select(WebhookEndpoint).where(
                WebhookEndpoint.tenant_id == tenant_id,
                WebhookEndpoint.is_enabled.is_(True),
            )
        ).scalars()
    )

    created = 0
    for endpoint in endpoints:
        if endpoint.event_types and event_type not in endpoint.event_types:
            continue
        existing = db.scalar(
            select(WebhookDelivery.id).where(
                WebhookDelivery.endpoint_id == endpoint.id,
                WebhookDelivery.event_id == event_id,
            )
        )
        if existing:
            continue
        delivery = WebhookDelivery(
            tenant_id=tenant_id,
            endpoint_id=endpoint.id,
            event_id=event_id,
            event_type=event_type,
            status=WebhookDeliveryStatus.pending,
            attempt_count=0,
            next_attempt_at=now,
            payload=payload,
            payload_hash=payload_hash,
        )
        db.add(delivery)
        created += 1

    return created


def enqueue_run_events(
    db: Session,
    *,
    run_id: uuid.UUID,
    base_url: str | None,
    drift_detected: bool,
    remediation_failed: bool,
) -> None:
    run = db.get(Run, run_id)
    if not run:
        return
    device = db.get(Device, run.device_id)
    if not device:
        return

    now = _utcnow_naive()
    status = getattr(run.status, "value", str(run.status))
    if status == "failed":
        event_id = uuid.uuid4()
        payload = build_run_event_payload(
            run=run,
            device=device,
            event_type="run.failed",
            event_id=event_id,
            occurred_at=run.ended_at or now,
            base_url=base_url,
        )
        enqueue_webhook_event(
            db,
            tenant_id=run.tenant_id,
            event_type="run.failed",
            payload=payload,
            event_id=event_id,
        )
    elif status == "succeeded":
        event_id = uuid.uuid4()
        payload = build_run_event_payload(
            run=run,
            device=device,
            event_type="run.succeeded",
            event_id=event_id,
            occurred_at=run.ended_at or now,
            base_url=base_url,
        )
        enqueue_webhook_event(
            db,
            tenant_id=run.tenant_id,
            event_type="run.succeeded",
            payload=payload,
            event_id=event_id,
        )

    if drift_detected:
        event_id = uuid.uuid4()
        payload = build_run_event_payload(
            run=run,
            device=device,
            event_type="drift.detected",
            event_id=event_id,
            occurred_at=run.ended_at or now,
            base_url=base_url,
        )
        enqueue_webhook_event(
            db,
            tenant_id=run.tenant_id,
            event_type="drift.detected",
            payload=payload,
            event_id=event_id,
        )

    if remediation_failed:
        event_id = uuid.uuid4()
        payload = build_run_event_payload(
            run=run,
            device=device,
            event_type="remediation.failed",
            event_id=event_id,
            occurred_at=run.ended_at or now,
            base_url=base_url,
        )
        enqueue_webhook_event(
            db,
            tenant_id=run.tenant_id,
            event_type="remediation.failed",
            payload=payload,
            event_id=event_id,
        )


async def send_webhook_request(
    client: httpx.AsyncClient,
    *,
    endpoint: WebhookEndpoint,
    payload: dict[str, Any],
    event_id: uuid.UUID,
    event_type: str,
) -> httpx.Response:
    payload_bytes = _serialize_payload(payload)
    timestamp = int(_utcnow_naive().timestamp())
    secret = _secret_for_endpoint(endpoint)
    signature = sign_payload(secret, payload_bytes, timestamp)

    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "X-Baseliner-Event-Id": str(event_id),
        "X-Baseliner-Event-Type": event_type,
        "X-Baseliner-Timestamp": str(timestamp),
        "X-Baseliner-Signature": f"v1={signature}",
    }
    for key, value in (endpoint.headers or {}).items():
        headers[str(key)] = str(value)

    return await client.post(endpoint.url, content=payload_bytes, headers=headers)


def classify_delivery_decision(status_code: int | None, error: str | None) -> str:
    if error:
        return DeliveryDecision.retry
    if status_code is None:
        return DeliveryDecision.retry
    if 200 <= status_code < 300:
        return DeliveryDecision.sent
    if status_code in (408, 429) or status_code >= 500:
        return DeliveryDecision.retry
    return DeliveryDecision.permanent_failed


def _compute_next_attempt(attempt_count: int, *, now: datetime) -> datetime | None:
    schedule = settings.webhook_retry_schedule_seconds
    if attempt_count <= 0:
        attempt_count = 1
    if attempt_count > len(schedule):
        return None
    base = float(schedule[attempt_count - 1])
    jitter = random.uniform(0.8, 1.2)
    return now + timedelta(seconds=base * jitter)


def _truncate_utf8(value: str | None, *, max_bytes: int) -> str | None:
    if value is None:
        return None
    raw = value.encode("utf-8", errors="replace")
    if len(raw) <= max_bytes:
        return value
    return raw[:max_bytes].decode("utf-8", errors="ignore")


def create_webhook_endpoint(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    name: str,
    url: str,
    event_types: list[str],
    headers: dict[str, Any] | None,
    created_by_actor_id: str | None,
) -> tuple[WebhookEndpoint, str]:
    validate_webhook_url(url)
    validate_event_types(event_types)

    secret = generate_secret()
    stored_secret, is_encrypted = _prepare_secret_for_storage(secret)

    endpoint = WebhookEndpoint(
        tenant_id=tenant_id,
        name=name,
        url=url,
        is_enabled=True,
        secret=stored_secret,
        secret_is_encrypted=is_encrypted,
        event_types=event_types,
        headers=headers or {},
        created_by_actor_id=created_by_actor_id,
    )
    db.add(endpoint)
    db.flush()
    return endpoint, secret


def update_webhook_endpoint(
    endpoint: WebhookEndpoint,
    *,
    name: str | None,
    url: str | None,
    is_enabled: bool | None,
    event_types: list[str] | None,
    headers: dict[str, Any] | None,
) -> WebhookEndpoint:
    if name is not None:
        endpoint.name = name
    if url is not None:
        validate_webhook_url(url)
        endpoint.url = url
    if is_enabled is not None:
        endpoint.is_enabled = bool(is_enabled)
    if event_types is not None:
        validate_event_types(event_types)
        endpoint.event_types = event_types
    if headers is not None:
        endpoint.headers = headers
    return endpoint


def _fetch_pending_deliveries(limit: int) -> list[DeliveryCandidate]:
    now = _utcnow_naive()
    with SessionLocal() as db:
        stmt = (
            select(WebhookDelivery, WebhookEndpoint)
            .join(WebhookEndpoint, WebhookEndpoint.id == WebhookDelivery.endpoint_id)
            .where(
                WebhookEndpoint.is_enabled.is_(True),
                WebhookDelivery.status.in_(
                    [WebhookDeliveryStatus.pending, WebhookDeliveryStatus.failed]
                ),
                WebhookDelivery.next_attempt_at <= now,
            )
            .order_by(WebhookDelivery.next_attempt_at.asc())
            .limit(limit)
        )
        rows = list(db.execute(stmt).all())

    candidates: list[DeliveryCandidate] = []
    for delivery, endpoint in rows:
        candidates.append(
            DeliveryCandidate(
                delivery_id=delivery.id,
                endpoint_id=endpoint.id,
                tenant_id=delivery.tenant_id,
                event_id=delivery.event_id,
                event_type=delivery.event_type,
                attempt_count=int(delivery.attempt_count or 0),
                payload=delivery.payload or {},
                endpoint_url=endpoint.url,
                endpoint_headers=endpoint.headers or {},
                endpoint_secret=endpoint.secret,
                endpoint_secret_is_encrypted=endpoint.secret_is_encrypted,
            )
        )
    return candidates


def _update_delivery_result(
    *,
    delivery_id: uuid.UUID,
    attempt_count: int,
    decision: str,
    status_code: int | None,
    response_snippet: str | None,
    error: str | None,
    now: datetime,
) -> None:
    with SessionLocal() as db:
        delivery = db.get(WebhookDelivery, delivery_id)
        if not delivery:
            return
        delivery.attempt_count = attempt_count
        delivery.last_status_code = status_code
        delivery.last_error = error
        delivery.last_response_snippet = response_snippet

        if decision == DeliveryDecision.sent:
            delivery.status = WebhookDeliveryStatus.sent
            delivery.next_attempt_at = now
        elif decision == DeliveryDecision.permanent_failed:
            delivery.status = WebhookDeliveryStatus.permanent_failed
            delivery.next_attempt_at = now
        else:
            next_attempt = _compute_next_attempt(attempt_count, now=now)
            if next_attempt is None:
                delivery.status = WebhookDeliveryStatus.permanent_failed
                delivery.next_attempt_at = now
            else:
                delivery.status = WebhookDeliveryStatus.failed
                delivery.next_attempt_at = next_attempt

        db.add(delivery)
        db.commit()


def _hydrate_endpoint(candidate: DeliveryCandidate) -> WebhookEndpoint:
    endpoint = WebhookEndpoint(
        id=candidate.endpoint_id,
        tenant_id=candidate.tenant_id,
        name="",
        url=candidate.endpoint_url,
        is_enabled=True,
        secret=candidate.endpoint_secret,
        secret_is_encrypted=candidate.endpoint_secret_is_encrypted,
        event_types=[],
        headers=candidate.endpoint_headers,
    )
    return endpoint


async def _deliver_pending_batch(
    client: httpx.AsyncClient, rate_limiter: DeliveryRateLimiter
) -> int:
    limit = settings.webhook_batch_size
    candidates = await asyncio.to_thread(_fetch_pending_deliveries, limit)
    processed = 0

    for candidate in candidates:
        if not rate_limiter.allow():
            return processed

        endpoint = _hydrate_endpoint(candidate)
        now = _utcnow_naive()
        response = None
        error = None
        try:
            response = await send_webhook_request(
                client,
                endpoint=endpoint,
                payload=candidate.payload,
                event_id=candidate.event_id,
                event_type=candidate.event_type,
            )
        except Exception as exc:
            error = str(exc)

        status_code = response.status_code if response is not None else None
        decision = classify_delivery_decision(status_code, error)

        response_text = None
        if response is not None:
            try:
                response_text = response.text
            except Exception:
                response_text = None

        response_snippet = _truncate_utf8(
            response_text, max_bytes=settings.webhook_response_snippet_bytes
        )

        await asyncio.to_thread(
            _update_delivery_result,
            delivery_id=candidate.delivery_id,
            attempt_count=candidate.attempt_count + 1,
            decision=decision,
            status_code=status_code,
            response_snippet=response_snippet,
            error=error,
            now=now,
        )
        processed += 1

    return processed


def _process_offline_devices() -> int:
    now = _utcnow_naive()
    cutoff = now - timedelta(seconds=settings.offline_threshold_seconds)
    state_changes = 0

    with SessionLocal() as db:
        stale_rows = list(
            db.execute(
                select(Device, DeviceOfflineState)
                .outerjoin(DeviceOfflineState, DeviceOfflineState.device_id == Device.id)
                .where(
                    Device.status == DeviceStatus.active,
                    Device.last_seen_at.is_not(None),
                    Device.last_seen_at < cutoff,
                )
            ).all()
        )

        for device, state in stale_rows:
            if state and state.is_offline:
                continue
            event_id = uuid.uuid4()
            payload = build_device_event_payload(
                device=device,
                event_type="device.offline",
                event_id=event_id,
                occurred_at=now,
                base_url=None,
            )
            enqueue_webhook_event(
                db,
                tenant_id=device.tenant_id,
                event_type="device.offline",
                payload=payload,
                event_id=event_id,
            )
            if state is None:
                state = DeviceOfflineState(
                    tenant_id=device.tenant_id,
                    device_id=device.id,
                )
                db.add(state)
            state.is_offline = True
            state.offline_since = now
            state.last_seen_at = device.last_seen_at
            state.last_emitted_at = now
            state.last_event_id = event_id
            db.add(state)
            state_changes += 1

        online_states = list(
            db.execute(
                select(DeviceOfflineState, Device)
                .join(Device, Device.id == DeviceOfflineState.device_id)
                .where(
                    DeviceOfflineState.is_offline.is_(True),
                    Device.last_seen_at.is_not(None),
                    Device.last_seen_at >= cutoff,
                )
            ).all()
        )
        for state, device in online_states:
            state.is_offline = False
            state.offline_since = None
            state.last_seen_at = device.last_seen_at
            db.add(state)
            state_changes += 1

        db.commit()
    return state_changes


__all__ = [
    "WEBHOOK_EVENT_TYPES",
    "WebhookWorker",
    "validate_webhook_url",
    "validate_event_types",
    "generate_secret",
    "sign_payload",
    "verify_signature",
    "enqueue_run_events",
    "enqueue_webhook_event",
    "build_run_event_payload",
    "build_device_event_payload",
    "create_webhook_endpoint",
    "update_webhook_endpoint",
    "classify_delivery_decision",
    "send_webhook_request",
]
