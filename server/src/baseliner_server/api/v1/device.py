from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError

# NOTE: dependencies live in api.deps; core.auth only contains the auth logic.
from baseliner_server.api.deps import get_current_device, get_scoped_session
from baseliner_server.core.tenancy import TenantScopedSession
from baseliner_server.db.models import (
    Device,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    LogEvent,
    Run,
    RunItem,
    RunKind,
    RunStatus,
    SoftwareSourceType,
    StepStatus,
)
from baseliner_server.middleware.rate_limit import enforce_device_reports_rate_limit
from baseliner_server.observability.metrics import (
    record_device_command_completion,
    record_device_command_lease_latency,
    record_report_ingest,
    set_device_command_oldest_pending_age_seconds,
    set_device_command_queue_depth,
)
from baseliner_server.schemas.device_commands import (
    CompleteDeviceCommandRequest,
    DeviceCommandEventRecord,
    DeviceCommandProgressRequest,
    DeviceCommandRecord,
)
from baseliner_server.schemas.policy import (
    DevicePolicyEnvelopeResponse,
    EffectivePolicyResponse,
)
from baseliner_server.schemas.report import SubmitReportRequest, SubmitReportResponse
from baseliner_server.schemas.script_library import ScriptLibraryBodyResponse
from baseliner_server.schemas.software_library import SoftwareLibraryScriptResponse
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.compliance_controls import resolve_run_item_controls
from baseliner_server.services.device_capabilities import canonicalize_resource_types
from baseliner_server.services.device_commands import append_command_event, command_progress_state
from baseliner_server.services.device_command_side_effects import (
    apply_rotate_token_terminal_side_effect,
)
from baseliner_server.services.policy_cache import (
    PolicyCacheKey,
    policy_snapshot_cache,
)
from baseliner_server.services.policy_compiler import compile_effective_policy
from baseliner_server.services.remediation_automation import enqueue_playbook_for_repeated_failures
from baseliner_server.services.report_cache import invalidate_cached_reports
from baseliner_server.services.script_library import (
    resolve_visible_script_library_item,
    resolved_script_content,
)
from baseliner_server.services.software_library_resolution import (
    resolve_visible_software_library_item,
)
from baseliner_server.services.updates import (
    clean_update_terminal_output,
    is_update_command,
    sanitize_update_command_data,
    sanitize_update_command_json_text,
    sync_update_offers_from_command,
)
from baseliner_server.services.webhooks import enqueue_run_events

router = APIRouter(tags=["device"])
logger = logging.getLogger(__name__)

REPORT_CACHE_FAMILIES_AFFECTED_BY_DEVICE_TELEMETRY = [
    "ops_software_failures",
    "ops_drift_hotspots",
    "ops_endpoint_instability",
    "inventory_coverage",
    "inventory_endpoints_with_issues",
    "ops_software_failure_details",
    "ops_drift_hotspot_trend",
    "ops_endpoint_instability_timeline",
    "compliance_scorecard",
    "compliance_device_posture_trend",
]


def utcnow() -> datetime:
    # NOTE: SQLite returns timezone-naive datetimes even when DateTime(timezone=True)
    # is used. Keep this helper timezone-naive (UTC) so comparisons don't explode.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_utc_naive(dt: datetime) -> datetime:
    """Coerce a datetime to timezone-naive UTC for safe comparisons."""

    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _coerce_step_status(value: str | None) -> StepStatus:
    """
    Accept legacy/agent strings and map to DB enum values used in previous dev versions
    DB StepStatus allows: not_run, ok, fail, skipped
    """
    v = (value or "").strip().lower()
    if v in ("", "none"):
        return StepStatus.not_run
    if v == "failed":
        v = "fail"
    try:
        return StepStatus(v)  # type: ignore[arg-type]
    except Exception:
        return StepStatus.not_run


def normalize_policy_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """
    Normalize policy_snapshot keys so we don't store a mix of camelCase/snake_case.
    """
    if not snapshot:
        return {}

    keymap = {
        "policyId": "policy_id",
        "policyName": "policy_name",
        "schemaVersion": "schema_version",
        "effectivePolicyHash": "effective_policy_hash",
    }

    out: dict[str, Any] = {}
    for k, v in snapshot.items():
        out[keymap.get(k, k)] = v
    return out


def _summary_int(summary: dict[str, Any], *keys: str) -> int | None:
    if not isinstance(summary, dict):
        return None
    for k in keys:
        if k not in summary:
            continue
        v = summary.get(k)
        if v is None:
            continue
        try:
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                return int(v)
            if isinstance(v, str) and v.strip():
                return int(float(v.strip()))
        except Exception:
            continue
    return None


def _summary_bool(summary: dict[str, Any], *keys: str) -> bool | None:
    if not isinstance(summary, dict):
        return None
    for k in keys:
        if k not in summary:
            continue
        v = summary.get(k)
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)):
            return bool(v)
        if isinstance(v, str):
            raw = v.strip().lower()
            if raw in {"true", "1", "yes"}:
                return True
            if raw in {"false", "0", "no"}:
                return False
    return None


def _summary_str(summary: dict[str, Any], *keys: str) -> str | None:
    if not isinstance(summary, dict):
        return None
    for k in keys:
        v = summary.get(k)
        if v is None:
            continue
        if isinstance(v, str):
            text = v.strip()
            if text:
                return text
            continue
        text = str(v).strip()
        if text:
            return text
    return None


def _is_item_failed(item: Any) -> bool:
    """Determine whether a reported item should be treated as failed.

    Failure semantics follow final outcome, not pre-remediation drift:
      - explicit item errors always fail the item
      - remediation/validation step failures fail the item
      - compliant_after=False fails the item
      - detect-only failure fails the item when no later successful step exists
    """

    def _status(value: str | None) -> str:
        return (value or "").strip().lower()

    def _step_failed(value: str | None) -> bool:
        return _status(value) in ("fail", "failed")

    def _step_ok(value: str | None) -> bool:
        return _status(value) == "ok"

    try:
        err = getattr(item, "error", None) or {}
        if isinstance(err, dict) and err.get("type"):
            return True

        status_detect = getattr(item, "status_detect", None)
        status_remediate = getattr(item, "status_remediate", None)
        status_validate = getattr(item, "status_validate", None)

        if _step_failed(status_remediate) or _step_failed(status_validate):
            return True

        compliant_after = getattr(item, "compliant_after", None)
        if compliant_after is False:
            return True
        if compliant_after is True:
            return False

        # Detect can fail on drift before remediation. Only treat as a terminal
        # failure when no later step indicates successful progression.
        if _step_failed(status_detect):
            if _step_ok(status_remediate) or _step_ok(status_validate):
                return False
            return True

        return False
    except Exception:
        return False


def _normalize_run_status(
    payload_status: str | None, *, items_total: int, items_failed: int
) -> RunStatus:
    """Normalize run status for storage.

    Device reports should always represent a completed execution.
    We override ambiguous statuses (running/partial/etc) to keep invariants.
    """
    if items_total == 0:
        status = (payload_status or "").strip().lower()
        if status in ("fail", "failed", "error"):
            return RunStatus.failed
        return RunStatus.succeeded
    return RunStatus.failed if items_failed > 0 else RunStatus.succeeded


def _etag_matches(if_none_match: str, etag: str) -> bool:
    """Best-effort If-None-Match matcher.

    We accept:
      - exact matches
      - weak validators (W/"...")
      - unquoted hashes (clients sometimes send bare sha256)
    """

    def _strip_weak(v: str) -> str:
        v = v.strip()
        if v.startswith("W/"):
            return v[2:].strip()
        return v

    want = etag.strip()
    want_unquoted = want.strip('"')

    for raw in (if_none_match or "").split(","):
        cand = _strip_weak(raw)
        if not cand:
            continue
        if cand == want or cand.strip('"') == want_unquoted:
            return True
    return False


def _policy_etag(policy_hash: str, policy_invalidated_at) -> str:
    token = policy_hash.strip()
    if policy_invalidated_at is not None:
        token = f"{token}:{policy_invalidated_at.isoformat()}"
    return f'"{token}"'


@router.get("/device/policy", response_model=DevicePolicyEnvelopeResponse)
def get_effective_policy(
    request: Request,
    response: Response,
    device: Device = Depends(get_current_device),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DevicePolicyEnvelopeResponse | Response:
    """Return the *effective* policy for this device.

    Devices can have multiple policy assignments. We compile them into a single
    document by priority (lowest number first), with 'first-wins' semantics on
    (type,id) for resources.
    """
    cache_key = PolicyCacheKey(
        tenant_id=device.tenant_id,
        device_id=device.id,
        policy_invalidated_at=device.policy_invalidated_at,
    )
    snap = policy_snapshot_cache.get(cache_key)
    server_cache_hit = snap is not None
    if snap is None:
        snap = compile_effective_policy(db, device)
        policy_snapshot_cache.put(cache_key, snap)

    # Determine a primary policy identity for clients that expect a single
    # policy_id/policy_name (e.g., the agent). The effective policy may be
    # composed from multiple sources; we pick the highest-priority source.
    sources = (snap.meta or {}).get("sources") or []
    primary = sources[0] if isinstance(sources, list) and sources else None
    primary_policy_id = (
        str(primary.get("policy_id")) if primary and primary.get("policy_id") else None
    )
    primary_policy_name = (
        str(primary.get("policy_name")) if primary and primary.get("policy_name") else None
    )
    primary_schema_version = (
        str(primary.get("schema_version"))
        if primary and primary.get("schema_version") is not None
        else "1"
    )

    # Use the effective policy hash as a stable ETag so devices can short-circuit
    # when nothing has changed.
    policy_hash = str(snap.meta.get("effective_hash") or "").strip()
    etag = _policy_etag(policy_hash, device.policy_invalidated_at)

    cache_control = "private, max-age=0, must-revalidate"
    cache_state = "hit" if server_cache_hit else "miss"

    # Allow client-side caching but require revalidation.
    response.headers["Cache-Control"] = cache_control
    response.headers["ETag"] = etag
    response.headers["X-Baseliner-Cache"] = cache_state

    inm = request.headers.get("if-none-match")
    if inm and _etag_matches(inm, etag):
        return Response(
            status_code=304,
            headers={
                "Cache-Control": cache_control,
                "ETag": etag,
                "X-Baseliner-Cache": cache_state,
            },
        )

    eff = EffectivePolicyResponse(
        policy_id=primary_policy_id,
        policy_name=primary_policy_name,
        schema_version=primary_schema_version,
        mode=snap.mode,
        document=snap.policy,
        effective_policy_hash=policy_hash,
        sources=snap.meta.get("sources") or [],
        compile=snap.meta.get("compile") or {},
        agent_settings=snap.meta.get("agent_settings") or {},
        agent_settings_meta=snap.meta.get("agent_settings_meta") or {},
        policy_invalidated_at=device.policy_invalidated_at,
    )

    # Return both an envelope and flattened fields for compatibility.
    envelope = DevicePolicyEnvelopeResponse(
        effective_policy=eff,
        policy_id=eff.policy_id,
        policy_name=eff.policy_name,
        schema_version=eff.schema_version,
        mode=eff.mode,
        document=eff.document,
        effective_policy_hash=eff.effective_policy_hash,
        sources=eff.sources,
        compile=eff.compile,
        agent_settings=eff.agent_settings,
        agent_settings_meta=eff.agent_settings_meta,
        policy_invalidated_at=eff.policy_invalidated_at,
    )

    return envelope.model_dump()


@router.get(
    "/device/software-library/items/{item_id}/script",
    response_model=SoftwareLibraryScriptResponse,
)
def get_software_library_script(
    item_id: uuid.UUID,
    request: Request,
    response: Response,
    kind: str = "install",
    device: Device = Depends(get_current_device),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> SoftwareLibraryScriptResponse | Response:
    """Fetch a single script body for a software library item.

    This endpoint is device-authenticated and tenant-safe:
      - tenant items are only visible to devices in that tenant
      - global items are visible to all tenants

    Response is marked no-store to avoid caching script bodies.
    """

    kind_norm = (kind or "").strip().lower()
    if kind_norm not in {"detect", "install", "uninstall"}:
        raise HTTPException(status_code=400, detail="Invalid kind")

    item = resolve_visible_software_library_item(db, tenant_id=device.tenant_id, item_id=item_id)
    if item is None or item.source_type != SoftwareSourceType.powershell:
        raise HTTPException(status_code=404, detail="Not Found")

    if kind_norm == "detect":
        script = item.detect_script or "exit 1"
    elif kind_norm == "install":
        script = (item.ps_script or "").strip()
    else:  # uninstall
        script = (item.ps_uninstall_script or "").strip()

    if kind_norm != "detect" and not script:
        raise HTTPException(status_code=404, detail="Not Found")

    sha256 = hashlib.sha256(script.encode("utf-8")).hexdigest()
    etag = f'"{sha256}"'

    # Mark responses no-store (sensitive scripts), but still allow conditional requests.
    # The agent may use ETag + If-None-Match for safe local caching.
    response.headers["Cache-Control"] = "no-store"
    response.headers["ETag"] = etag

    if request is not None:
        inm = request.headers.get("if-none-match")
        if inm:
            # If-None-Match can be a comma-separated list; handle quotes/W/ prefix.
            candidates = [c.strip() for c in inm.split(",")]
            norm = {c.lstrip("W/").strip() for c in candidates if c}
            if etag in norm or sha256 in norm or f'"{sha256}"' in norm:
                return Response(
                    status_code=304, headers={"Cache-Control": "no-store", "ETag": etag}
                )

    return SoftwareLibraryScriptResponse(
        id=str(item.id), kind=kind_norm, script=script, sha256=sha256
    )


@router.get(
    "/script-library/{item_id}/body",
    response_model=ScriptLibraryBodyResponse,
    deprecated=True,
)
@router.get(
    "/device/script-library/{item_id}/body",
    response_model=ScriptLibraryBodyResponse,
)
def get_script_library_body(
    item_id: uuid.UUID,
    request: Request,
    response: Response,
    device: Device = Depends(get_current_device),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> ScriptLibraryBodyResponse | Response:
    item = resolve_visible_script_library_item(db, tenant_id=device.tenant_id, item_id=item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not Found")

    body, sha256, _version_id = resolved_script_content(item)
    etag = f'"{sha256}"'

    response.headers["Cache-Control"] = "no-store"
    response.headers["ETag"] = etag

    inm = request.headers.get("if-none-match") if request is not None else None
    if inm:
        candidates = {c.lstrip("W/").strip() for c in inm.split(",") if c.strip()}
        if etag in candidates or sha256 in candidates or f'"{sha256}"' in candidates:
            return Response(status_code=304, headers={"Cache-Control": "no-store", "ETag": etag})

    return ScriptLibraryBodyResponse(id=str(item.id), body=body, sha256=sha256)


@router.post(
    "/device/reports",
    response_model=SubmitReportResponse,
    dependencies=[Depends(enforce_device_reports_rate_limit)],
)
def submit_report(
    payload: SubmitReportRequest,
    request: Request,
    device: Device = Depends(get_current_device),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> SubmitReportResponse:
    try:
        return _submit_report_impl(payload, request, device, db)
    except HTTPException as exc:
        reason = "validation" if exc.status_code in (400, 422) else "other"
        record_report_ingest(outcome="fail", reason=reason)
        raise
    except Exception:
        record_report_ingest(outcome="fail", reason="other")
        raise


def _submit_report_impl(
    payload: SubmitReportRequest,
    request: Request,
    device: Device,
    db: TenantScopedSession,
) -> SubmitReportResponse:
    idempotency_key = (payload.idempotency_key or "").strip() or None

    def _get_existing_run() -> Run | None:
        if not idempotency_key:
            return None
        return db.scalar(
            select(Run).where(
                Run.device_id == device.id,
                Run.idempotency_key == idempotency_key,
            )
        )

    existing_run = _get_existing_run()
    if existing_run:
        record_report_ingest(outcome="success", reason="other")
        return SubmitReportResponse(run_id=str(existing_run.id))

    snapshot = normalize_policy_snapshot(payload.policy_snapshot or {})

    # Authoritative counts from items (do not trust client summary).
    items_total_calc = len(payload.items or [])
    items_failed_calc = sum(1 for it in (payload.items or []) if _is_item_failed(it))
    items_changed_calc = sum(
        1 for it in (payload.items or []) if bool(getattr(it, "changed", False))
    )
    drift_detected = any(
        (
            getattr(it, "compliant_after", None) is False
            or _coerce_step_status(getattr(it, "status_validate", None)) == StepStatus.fail
            or _coerce_step_status(getattr(it, "status_detect", None)) == StepStatus.fail
        )
        for it in (payload.items or [])
    )
    remediation_failed = any(
        _coerce_step_status(getattr(it, "status_remediate", None)) == StepStatus.fail
        for it in (payload.items or [])
    )

    ended_at = payload.ended_at or utcnow()
    status = _normalize_run_status(
        payload.status, items_total=items_total_calc, items_failed=items_failed_calc
    )

    summary = payload.summary or {}
    if not isinstance(summary, dict):
        summary = {}

    # Allow duration to be supplied by the agent (optional).
    duration_ms = _summary_int(summary, "duration_ms", "durationMs")

    # Ensure canonical summary keys exist for operator QoL endpoints.
    summary["items_total"] = int(items_total_calc)
    summary["items_failed"] = int(items_failed_calc)
    summary["items_changed"] = int(items_changed_calc)
    if duration_ms is not None:
        summary["duration_ms"] = int(duration_ms)

    # Optional legacy mirror for older tooling.
    summary.setdefault("itemsTotal", summary["items_total"])
    summary.setdefault("failed", summary["items_failed"])

    validation_mode = _summary_str(summary, "validation_mode", "validationMode")
    if validation_mode:
        summary["validation_mode"] = validation_mode

    drift_suspected = _summary_bool(summary, "drift_suspected", "driftSuspected")
    if drift_suspected is not None:
        summary["drift_suspected"] = drift_suspected

    last_full_sweep_at = _summary_str(summary, "last_full_sweep_at", "lastFullSweepAt")
    if last_full_sweep_at:
        summary["last_full_sweep_at"] = last_full_sweep_at

    observed_state_hash = _summary_str(
        summary,
        "last_observed_state_hash",
        "lastObservedStateHash",
        "observed_state_hash",
        "observedStateHash",
    )
    if observed_state_hash:
        summary["last_observed_state_hash"] = observed_state_hash
        summary.setdefault("observed_state_hash", observed_state_hash)

    # Update device agent_version if it has changed
    if payload.agent_version and payload.agent_version != device.agent_version:
        device.agent_version = payload.agent_version
        db.add(device)

    reported_supported_types = sorted(canonicalize_resource_types(payload.supported_resource_types))
    if reported_supported_types:
        attrs = device.device_attributes if isinstance(device.device_attributes, dict) else {}
        attrs = dict(attrs)
        attrs["supported_resource_types"] = reported_supported_types
        attrs["supported_resource_types_updated_at"] = utcnow().isoformat()
        device.device_attributes = attrs
        db.add(device)

    run = Run(
        tenant_id=device.tenant_id,
        device_id=device.id,
        started_at=payload.started_at,
        ended_at=ended_at,
        kind=RunKind((payload.run_kind or "apply").lower())
        if (payload.run_kind or "apply").lower() in ("apply", "heartbeat")
        else RunKind.apply,
        status=status,
        agent_version=payload.agent_version,
        correlation_id=getattr(getattr(request, "state", None), "correlation_id", None),
        idempotency_key=idempotency_key,
        effective_policy_hash=payload.effective_policy_hash,  # agent sends server hash (or fallback)
        policy_snapshot=snapshot,
        summary=summary,
    )
    db.add(run)
    try:
        db.flush()  # run.id available
    except IntegrityError:
        db.rollback()
        existing_run = _get_existing_run()
        if existing_run:
            record_report_ingest(outcome="success", reason="other")
            return SubmitReportResponse(run_id=str(existing_run.id))
        raise

    # Items (we store ordinal so logs can reference it)
    ordinal_to_item_id: dict[int, uuid.UUID] = {}
    for item in payload.items or []:
        policy_id: uuid.UUID | None = None
        raw_policy_id = snapshot.get("policy_id")
        if raw_policy_id:
            try:
                policy_id = uuid.UUID(str(raw_policy_id))
            except Exception:
                policy_id = None

        run_item = RunItem(
            tenant_id=run.tenant_id,
            run_id=run.id,
            resource_type=item.resource_type,
            resource_id=item.resource_id,
            name=item.name,
            ordinal=item.ordinal,
            compliant_before=item.compliant_before,
            compliant_after=item.compliant_after,
            changed=item.changed,
            reboot_required=item.reboot_required,
            status_detect=_coerce_step_status(item.status_detect),
            status_remediate=_coerce_step_status(item.status_remediate),
            status_validate=_coerce_step_status(item.status_validate),
            started_at=item.started_at,
            ended_at=item.ended_at,
            evidence=item.evidence or {},
            controls_json=resolve_run_item_controls(
                db,
                tenant_id=run.tenant_id,
                policy_id=policy_id,
                policy_snapshot=snapshot,
                resource_type=item.resource_type,
                resource_id=item.resource_id,
                reported_controls=[
                    c.model_dump() if hasattr(c, "model_dump") else c for c in (item.controls or [])
                ],
            ),
            error=item.error or {},
        )
        db.add(run_item)
        db.flush()
        ordinal_to_item_id[item.ordinal] = run_item.id

    # Logs
    if payload.status and payload.status != status.value:
        # Useful breadcrumb for debugging client/server mismatch.
        db.add(
            LogEvent(
                tenant_id=run.tenant_id,
                run_id=run.id,
                run_item_id=None,
                ts=utcnow(),
                level="warning",
                message="server normalized run status",
                data={
                    "reported": payload.status,
                    "stored": status.value,
                    "items_failed": items_failed_calc,
                },
            )
        )

    for log in payload.logs or []:
        run_item_id = None
        if log.run_item_ordinal is not None:
            run_item_id = ordinal_to_item_id.get(log.run_item_ordinal)

        db.add(
            LogEvent(
                tenant_id=run.tenant_id,
                run_id=run.id,
                run_item_id=run_item_id,
                ts=log.ts or utcnow(),
                level=log.level,
                message=log.message,
                data=log.data or {},
            )
        )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_run = _get_existing_run()
        if existing_run:
            record_report_ingest(outcome="success", reason="other")
            return SubmitReportResponse(run_id=str(existing_run.id))
        raise

    try:
        invalidate_cached_reports(
            db,
            tenant_id=run.tenant_id,
            families=REPORT_CACHE_FAMILIES_AFFECTED_BY_DEVICE_TELEMETRY,
        )
    except Exception:
        db.rollback()
        logger.exception("Failed to invalidate report cache for tenant %s", run.tenant_id)

    try:
        enqueue_playbook_for_repeated_failures(db, run_id=run.id)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to enqueue remediation playbook for run %s", run.id)

    try:
        base_url = str(request.base_url).rstrip("/") if request is not None else None
        enqueue_run_events(
            db,
            run_id=run.id,
            base_url=base_url,
            drift_detected=drift_detected,
            remediation_failed=remediation_failed,
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to enqueue webhook events for run %s", run.id)

    record_report_ingest(outcome="success", reason="other")
    return SubmitReportResponse(run_id=str(run.id))


# ---------------------------------------------------------------------------
# Device commands (poll -> lease -> complete)
# ---------------------------------------------------------------------------


MAX_COMMAND_OUTPUT_BYTES = 64 * 1024
LEASE_SECONDS = 900


def _truncate_utf8(value: str | None, *, max_bytes: int) -> str | None:
    if value is None:
        return None
    raw = value.encode("utf-8", errors="replace")
    if len(raw) <= max_bytes:
        return value
    return raw[:max_bytes].decode("utf-8", errors="ignore")


def _refresh_device_command_queue_metrics(db: TenantScopedSession) -> None:
    now = _as_utc_naive(utcnow())
    pending_count = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceCommand)
            .where(
                DeviceCommand.status == DeviceCommandStatus.pending,
                or_(DeviceCommand.expires_at.is_(None), DeviceCommand.expires_at > now),
            )
        )
        or 0
    )
    leased_count = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceCommand)
            .where(
                DeviceCommand.status == DeviceCommandStatus.leased,
                or_(DeviceCommand.lease_expires_at.is_(None), DeviceCommand.lease_expires_at > now),
            )
        )
        or 0
    )
    oldest_pending = db.scalar(
        select(func.min(DeviceCommand.created_at)).where(
            DeviceCommand.status == DeviceCommandStatus.pending,
            or_(DeviceCommand.expires_at.is_(None), DeviceCommand.expires_at > now),
        )
    )
    age_seconds = 0
    if oldest_pending:
        age_seconds = max(0, int((now - _as_utc_naive(oldest_pending)).total_seconds()))
    set_device_command_queue_depth(pending=pending_count, leased=leased_count)
    set_device_command_oldest_pending_age_seconds(age_seconds=age_seconds)


def _device_command_record(row: DeviceCommand) -> DeviceCommandRecord:
    payload_obj = row.payload if isinstance(row.payload, dict) else {}
    return DeviceCommandRecord(
        id=row.id,
        tenant_id=row.tenant_id,
        device_id=row.device_id,
        type=row.type.value,
        payload=payload_obj,
        priority=int(row.priority or 100),
        status=row.status.value,
        created_at=row.created_at,
        expires_at=row.expires_at,
        leased_at=row.leased_at,
        lease_expires_at=row.lease_expires_at,
        leased_by_device_id=row.leased_by_device_id,
        completed_at=row.completed_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        last_progress_at=row.last_progress_at,
        last_progress_message=row.last_progress_message,
        progress_state=command_progress_state(row),
        output=row.output,
        error=row.error,
    )


@router.get("/device/commands/next", response_model=DeviceCommandRecord)
def get_next_command(
    device: Device = Depends(get_current_device),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeviceCommandRecord | Response:
    now = _as_utc_naive(utcnow())
    row = db.scalar(
        select(DeviceCommand)
        .where(
            DeviceCommand.tenant_id == device.tenant_id,
            DeviceCommand.device_id == device.id,
            DeviceCommand.status == DeviceCommandStatus.pending,
            or_(DeviceCommand.expires_at.is_(None), DeviceCommand.expires_at > now),
        )
        .order_by(DeviceCommand.priority.asc(), DeviceCommand.created_at.asc())
    )
    if not row:
        return Response(status_code=204)

    return _device_command_record(row)


@router.post("/device/commands/{command_id}/lease", response_model=DeviceCommandRecord)
def lease_command(
    request: Request,
    command_id: uuid.UUID,
    device: Device = Depends(get_current_device),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeviceCommandRecord:
    now = _as_utc_naive(utcnow())
    lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)

    stmt = (
        update(DeviceCommand)
        .where(
            DeviceCommand.id == command_id,
            DeviceCommand.tenant_id == device.tenant_id,
            DeviceCommand.device_id == device.id,
            or_(DeviceCommand.expires_at.is_(None), DeviceCommand.expires_at > now),
            (
                (DeviceCommand.status == DeviceCommandStatus.pending)
                | (
                    (DeviceCommand.status == DeviceCommandStatus.leased)
                    & (DeviceCommand.lease_expires_at <= now)
                )
            ),
        )
        .values(
            status=DeviceCommandStatus.leased,
            leased_at=now,
            lease_expires_at=lease_expires_at,
            leased_by_device_id=device.id,
        )
    )

    res = db.execute(stmt)
    if res.rowcount != 1:
        existing = db.get(DeviceCommand, command_id)
        if (
            not existing
            or existing.tenant_id != device.tenant_id
            or existing.device_id != device.id
        ):
            raise HTTPException(status_code=404, detail="Command not found")
        existing_expires_at = _as_utc_naive(existing.expires_at) if existing.expires_at else None
        if existing_expires_at and existing_expires_at <= now:
            raise HTTPException(status_code=404, detail="Command expired")
        existing_lease_expires_at = (
            _as_utc_naive(existing.lease_expires_at) if existing.lease_expires_at else None
        )
        if existing.status == DeviceCommandStatus.leased and (
            existing_lease_expires_at is None or existing_lease_expires_at > now
        ):
            raise HTTPException(status_code=409, detail="Command already leased")
        raise HTTPException(status_code=409, detail="Command not leasable")

    db.flush()
    row = db.get(DeviceCommand, command_id)
    assert row is not None
    record_device_command_lease_latency(
        latency_seconds=max(
            0.0, (_as_utc_naive(now) - _as_utc_naive(row.created_at)).total_seconds()
        )
    )
    _refresh_device_command_queue_metrics(db)

    append_command_event(
        db,
        tenant_id=row.tenant_id,
        command_id=row.id,
        device_id=row.device_id,
        phase="lease",
        level="info",
        message="Command leased by endpoint.",
        data={"lease_expires_at": lease_expires_at.isoformat()},
    )

    emit_admin_audit(
        db,
        request,
        tenant_id=device.tenant_id,
        actor_type="device",
        actor_id=str(device.id),
        action="device_command.leased",
        target_type="device_command",
        target_id=str(row.id),
        data={"lease_expires_at": lease_expires_at.isoformat()},
    )

    db.commit()

    return _device_command_record(row)


@router.post("/device/commands/{command_id}/complete", response_model=DeviceCommandRecord)
def complete_command(
    request: Request,
    command_id: uuid.UUID,
    payload: CompleteDeviceCommandRequest,
    device: Device = Depends(get_current_device),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeviceCommandRecord:
    status_in = (payload.status or "").strip().lower()
    if status_in not in {"succeeded", "failed"}:
        raise HTTPException(status_code=400, detail="Invalid status")

    out = _truncate_utf8(payload.output, max_bytes=MAX_COMMAND_OUTPUT_BYTES)
    err = _truncate_utf8(payload.error, max_bytes=MAX_COMMAND_OUTPUT_BYTES)
    existing = db.get(DeviceCommand, command_id)
    if (
        existing
        and existing.tenant_id == device.tenant_id
        and existing.device_id == device.id
        and is_update_command(existing)
    ):
        out = _truncate_utf8(
            sanitize_update_command_json_text(out),
            max_bytes=MAX_COMMAND_OUTPUT_BYTES,
        )
        err = _truncate_utf8(
            clean_update_terminal_output(err) or None,
            max_bytes=MAX_COMMAND_OUTPUT_BYTES,
        )
    now = _as_utc_naive(utcnow())

    stmt = (
        update(DeviceCommand)
        .where(
            DeviceCommand.id == command_id,
            DeviceCommand.tenant_id == device.tenant_id,
            DeviceCommand.device_id == device.id,
            DeviceCommand.status == DeviceCommandStatus.leased,
            DeviceCommand.leased_by_device_id == device.id,
        )
        .values(
            status=DeviceCommandStatus(status_in),
            completed_at=now,
            started_at=_as_utc_naive(payload.started_at) if payload.started_at else None,
            finished_at=_as_utc_naive(payload.finished_at) if payload.finished_at else now,
            last_progress_at=now,
            last_progress_message=f"Command completion reported ({status_in}).",
            output=out,
            error=err,
        )
    )
    res = db.execute(stmt)
    if res.rowcount != 1:
        existing = db.get(DeviceCommand, command_id)
        if (
            not existing
            or existing.tenant_id != device.tenant_id
            or existing.device_id != device.id
        ):
            raise HTTPException(status_code=404, detail="Command not found")
        raise HTTPException(status_code=409, detail="Command not completable")

    db.flush()
    row = db.get(DeviceCommand, command_id)
    assert row is not None
    record_device_command_completion(status=status_in)
    _refresh_device_command_queue_metrics(db)

    append_command_event(
        db,
        tenant_id=row.tenant_id,
        command_id=row.id,
        device_id=row.device_id,
        phase="complete",
        level="error" if status_in == "failed" else "info",
        message="Command completion acknowledged by server.",
        data={
            "status": status_in,
            "started_at": payload.started_at.isoformat() if payload.started_at else None,
            "finished_at": payload.finished_at.isoformat() if payload.finished_at else None,
            "request_id": request.headers.get("x-request-id"),
        },
    )

    emit_admin_audit(
        db,
        request,
        tenant_id=device.tenant_id,
        actor_type="device",
        actor_id=str(device.id),
        action="device_command.completed",
        target_type="device_command",
        target_id=str(row.id),
        data={
            "status": status_in,
            "started_at": payload.started_at.isoformat() if payload.started_at else None,
            "finished_at": payload.finished_at.isoformat() if payload.finished_at else None,
        },
    )

    try:
        sync_update_offers_from_command(db, row=row)
    except Exception:
        logger.exception("Failed to sync update offers from command %s", row.id)

    # Token rotation side effect: on success revoke old token; on failure revoke
    # the minted-but-undelivered new token so it doesn't accumulate as dead weight.
    if row.type == DeviceCommandType.rotate_token:
        apply_rotate_token_terminal_side_effect(db, row=row, status=status_in, now=now)

    db.commit()

    return _device_command_record(row)


@router.post("/device/commands/{command_id}/progress", response_model=DeviceCommandEventRecord)
def post_command_progress(
    command_id: uuid.UUID,
    payload: DeviceCommandProgressRequest,
    device: Device = Depends(get_current_device),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DeviceCommandEventRecord:
    row = db.get(DeviceCommand, command_id)
    if not row or row.tenant_id != device.tenant_id or row.device_id != device.id:
        raise HTTPException(status_code=404, detail="Command not found")

    if row.status not in {
        DeviceCommandStatus.leased,
        DeviceCommandStatus.pending,
        DeviceCommandStatus.succeeded,
        DeviceCommandStatus.failed,
    }:
        raise HTTPException(status_code=409, detail="Command not progress-reportable")

    progress_ts = _as_utc_naive(payload.ts) if payload.ts else utcnow()
    row.last_progress_at = progress_ts
    event_message = payload.message
    event_data = payload.data or {}
    if is_update_command(row):
        event_message = clean_update_terminal_output(event_message) or payload.message
        event_data = sanitize_update_command_data(event_data)

    row.last_progress_message = event_message[:2000]
    if row.started_at is None and row.status == DeviceCommandStatus.leased:
        row.started_at = progress_ts
    db.add(row)

    event = append_command_event(
        db,
        tenant_id=row.tenant_id,
        command_id=row.id,
        device_id=row.device_id,
        phase=payload.phase,
        level=payload.level,
        message=event_message,
        data=event_data,
        created_at=progress_ts,
    )
    db.commit()

    return DeviceCommandEventRecord(
        id=event.id,
        tenant_id=event.tenant_id,
        command_id=event.command_id,
        device_id=event.device_id,
        sequence=int(event.sequence),
        phase=event.phase,
        level=event.level,
        message=event.message,
        data=event.data or {},
        created_at=event.created_at,
    )
