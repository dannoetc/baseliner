from __future__ import annotations

import csv
import io
import json
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from baseliner_server.core.config import settings
from baseliner_server.db.models import (
    EvidenceExport,
    EvidenceExportStatus,
    ExposureWindow,
    ExposureWindowStatus,
    ProofRecord,
    ProofRecordStatus,
    Run,
    RunItem,
    RunKind,
    Tenant,
)
from baseliner_server.schemas.compliance_reports import (
    ComplianceReportExportListItem,
    ComplianceReportExportListResponse,
    ComplianceReportExportResponse,
)
from baseliner_server.schemas.proof_of_control import (
    ExposureWindowListResponse,
    ExposureWindowSummary,
    ProofRecordDetail,
    ProofRecordListResponse,
    ProofRecordSummary,
)
from baseliner_server.services.compliance_controls import resolve_run_item_controls
from baseliner_server.services.report_export_storage import get_report_export_storage


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _normalize_dt(value: datetime | None) -> datetime:
    if value is None:
        return _utc_now()
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _parse_uuid(value: Any) -> uuid.UUID | None:
    if value in (None, ""):
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


def _status(value: Any) -> str | None:
    if value is None:
        return None
    return getattr(value, "value", None) or str(value)


def _is_failed_step(value: Any) -> bool:
    return str(_status(value) or "").strip().lower() in {"fail", "failed", "error"}


def _run_item_noncompliant(item: RunItem) -> bool:
    if item.compliant_after is False:
        return True
    if _is_failed_step(item.status_remediate) or _is_failed_step(item.status_validate):
        return True
    if isinstance(item.error, dict) and item.error.get("type"):
        return True
    return False


def _run_item_closing_status(item: RunItem, has_open_window: bool) -> ProofRecordStatus | None:
    if not has_open_window and not (
        item.compliant_before is False and item.compliant_after is True
    ):
        return None
    if item.compliant_after is not True:
        return None
    if bool(item.changed) or item.compliant_before is False:
        return ProofRecordStatus.remediated
    return ProofRecordStatus.validated_compliant


def _scope_key(
    *,
    device_id: uuid.UUID | None,
    baseline_pack_id: uuid.UUID | None,
    framework: str,
    control_id: str,
    resource_type: str,
    resource_id: str,
) -> tuple[str, str, str, str, str, str]:
    return (
        str(device_id or ""),
        str(baseline_pack_id or ""),
        framework.strip().lower(),
        control_id.strip().lower(),
        resource_type.strip().lower(),
        resource_id.strip().lower(),
    )


def _window_scope_filters(
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID | None,
    baseline_pack_id: uuid.UUID | None,
    framework: str,
    control_id: str,
    resource_type: str,
    resource_id: str,
) -> list[Any]:
    filters: list[Any] = [
        ExposureWindow.tenant_id == tenant_id,
        ExposureWindow.framework == framework,
        ExposureWindow.control_id == control_id,
        ExposureWindow.resource_type == resource_type,
        ExposureWindow.resource_id == resource_id,
    ]
    if device_id is None:
        filters.append(ExposureWindow.device_id.is_(None))
    else:
        filters.append(ExposureWindow.device_id == device_id)
    if baseline_pack_id is None:
        filters.append(ExposureWindow.baseline_pack_id.is_(None))
    else:
        filters.append(ExposureWindow.baseline_pack_id == baseline_pack_id)
    return filters


def _same_run_closure_started_at(run: Run, item: RunItem, event_at: datetime) -> datetime:
    return _normalize_dt(item.started_at or run.started_at or event_at)


def _ensure_closed_window_for_proof_record(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    record: ProofRecord,
    first_noncompliant_at: datetime,
) -> tuple[ExposureWindow | None, bool]:
    pre_state = dict(record.pre_state_json or {})
    post_state = dict(record.post_state_json or {})
    if record.status != ProofRecordStatus.remediated:
        return None, False
    if pre_state.get("compliant") is not False or post_state.get("compliant") is not True:
        return None, False

    scope_filters = _window_scope_filters(
        tenant_id=tenant_id,
        device_id=record.device_id,
        baseline_pack_id=record.baseline_pack_id,
        framework=record.framework,
        control_id=record.control_id,
        resource_type=record.resource_type,
        resource_id=record.resource_id,
    )
    existing = db.scalar(
        select(ExposureWindow).where(
            *scope_filters,
            or_(
                ExposureWindow.latest_proof_record_id == record.id,
                and_(
                    ExposureWindow.first_noncompliant_at == first_noncompliant_at,
                    ExposureWindow.remediated_at == record.event_at,
                ),
            ),
        )
    )
    if existing is not None:
        return existing, False

    event_at = _normalize_dt(record.event_at)
    window = ExposureWindow(
        tenant_id=tenant_id,
        device_id=record.device_id,
        device_key=record.device_key,
        hostname=record.hostname,
        baseline_pack_id=record.baseline_pack_id,
        baseline_pack_name=record.baseline_pack_name,
        framework=record.framework,
        control_id=record.control_id,
        control_title=record.control_title,
        severity=record.severity,
        resource_type=record.resource_type,
        resource_id=record.resource_id,
        status=ExposureWindowStatus.remediated,
        first_noncompliant_at=first_noncompliant_at,
        last_noncompliant_at=event_at,
        remediated_at=event_at,
        exposure_duration_seconds=max(
            0,
            int((event_at - first_noncompliant_at).total_seconds()),
        ),
        latest_proof_record_id=record.id,
        latest_status=record.status.value,
    )
    try:
        with db.begin_nested():
            db.add(window)
            db.flush()
    except IntegrityError:
        existing = db.scalar(
            select(ExposureWindow).where(
                *scope_filters,
                ExposureWindow.latest_proof_record_id == record.id,
            )
        )
        return existing, False
    return window, True


def _backfill_same_run_closed_windows(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID | None,
) -> int:
    stmt = select(ProofRecord).where(
        ProofRecord.tenant_id == tenant_id,
        ProofRecord.status == ProofRecordStatus.remediated,
    )
    if baseline_pack_id is not None:
        stmt = stmt.where(ProofRecord.baseline_pack_id == baseline_pack_id)

    created = 0
    for record in db.scalars(stmt.order_by(ProofRecord.event_at.asc(), ProofRecord.id.asc())).all():
        first_noncompliant_at = _normalize_dt(record.source_run_started_at or record.event_at)
        _window, window_created = _ensure_closed_window_for_proof_record(
            db,
            tenant_id=tenant_id,
            record=record,
            first_noncompliant_at=first_noncompliant_at,
        )
        if window_created:
            created += 1
    return created


def _build_links(tenant_id: uuid.UUID, record: ProofRecord) -> dict[str, Any]:
    run_id = str(record.source_run_id) if record.source_run_id else None
    return {
        "run": f"/logs?tab=runs&runId={run_id}" if run_id else None,
        "run_api": f"/api/v1/admin/runs/{run_id}" if run_id else None,
        "evidence_json": f"/api/v1/admin/runs/{run_id}/evidence.json" if run_id else None,
        "proof_record": f"/api/v1/tenants/{tenant_id}/proof-of-control/records/{record.id}",
    }


def _load_existing_proof_record(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    source_run_item_id: uuid.UUID,
    framework: str,
    control_id: str,
) -> ProofRecord | None:
    return db.scalar(
        select(ProofRecord).where(
            ProofRecord.tenant_id == tenant_id,
            ProofRecord.source_run_item_id == source_run_item_id,
            ProofRecord.framework == framework,
            ProofRecord.control_id == control_id,
        )
    )


def _lock_materialization_scope(db: Session, *, tenant_id: uuid.UUID) -> None:
    db.execute(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update()).first()


def _latest_materialized_event_at(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID | None,
) -> datetime | None:
    if baseline_pack_id is None:
        return None
    return db.scalar(
        select(func.max(ProofRecord.event_at)).where(
            ProofRecord.tenant_id == tenant_id,
            ProofRecord.baseline_pack_id == baseline_pack_id,
        )
    )


def _run_item_event_expr() -> Any:
    return func.coalesce(RunItem.ended_at, Run.ended_at, RunItem.started_at, Run.started_at)


def _load_open_window(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    scope: tuple[str, str, str, str, str, str],
) -> ExposureWindow | None:
    device_id, baseline_pack_id, framework, control_id, resource_type, resource_id = scope
    stmt = select(ExposureWindow).where(
        ExposureWindow.tenant_id == tenant_id,
        ExposureWindow.framework == framework,
        ExposureWindow.control_id == control_id,
        ExposureWindow.resource_type == resource_type,
        ExposureWindow.resource_id == resource_id,
        ExposureWindow.status == ExposureWindowStatus.open,
    )
    if device_id:
        stmt = stmt.where(ExposureWindow.device_id == uuid.UUID(device_id))
    else:
        stmt = stmt.where(ExposureWindow.device_id.is_(None))
    if baseline_pack_id:
        stmt = stmt.where(ExposureWindow.baseline_pack_id == uuid.UUID(baseline_pack_id))
    else:
        stmt = stmt.where(ExposureWindow.baseline_pack_id.is_(None))
    return db.scalar(stmt.order_by(ExposureWindow.first_noncompliant_at.desc()).limit(1))


def _control_payload(
    db: Session,
    *,
    run: Run,
    item: RunItem,
) -> list[dict[str, Any]]:
    policy_snapshot = run.policy_snapshot if isinstance(run.policy_snapshot, dict) else {}
    policy_id = _parse_uuid(policy_snapshot.get("policy_id"))
    return resolve_run_item_controls(
        db,
        tenant_id=run.tenant_id,
        policy_id=policy_id,
        policy_snapshot=policy_snapshot,
        resource_type=item.resource_type,
        resource_id=item.resource_id,
        reported_controls=item.controls_json or [],
    )


def _record_payloads(
    item: RunItem,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    evidence = dict(item.evidence or {})
    pre_state = {
        "compliant": item.compliant_before,
        "observed": evidence.get("observed"),
        "status_detect": _status(item.status_detect),
    }
    post_state = {
        "compliant": item.compliant_after,
        "desired": evidence.get("desired"),
        "status_validate": _status(item.status_validate),
    }
    remediation = {
        "changed": bool(item.changed),
        "reboot_required": bool(item.reboot_required),
        "status_remediate": _status(item.status_remediate),
        "error": item.error or {},
    }
    validation = {
        "status_validate": _status(item.status_validate),
        "compliant_after": item.compliant_after,
    }
    return pre_state, post_state, remediation, validation


def materialize_proof_of_control(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID | None = None,
) -> int:
    _lock_materialization_scope(db, tenant_id=tenant_id)
    backfilled = _backfill_same_run_closed_windows(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
    )
    latest_event_at = _latest_materialized_event_at(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
    )
    existing_keys: set[tuple[str, str, str]] = set()
    if latest_event_at is None:
        existing_proof_stmt = select(
            ProofRecord.source_run_item_id,
            ProofRecord.framework,
            ProofRecord.control_id,
        ).where(ProofRecord.tenant_id == tenant_id)
        if baseline_pack_id is not None:
            existing_proof_stmt = existing_proof_stmt.where(
                ProofRecord.baseline_pack_id == baseline_pack_id
            )
        existing_keys = {
            (str(source_run_item_id) if source_run_item_id else "", framework, control_id)
            for source_run_item_id, framework, control_id in db.execute(existing_proof_stmt).all()
        }

    open_window_stmt = select(ExposureWindow).where(
        ExposureWindow.tenant_id == tenant_id,
        ExposureWindow.status == ExposureWindowStatus.open,
    )
    if baseline_pack_id is not None:
        open_window_stmt = open_window_stmt.where(
            ExposureWindow.baseline_pack_id == baseline_pack_id
        )
    open_windows = {
        _scope_key(
            device_id=row.device_id,
            baseline_pack_id=row.baseline_pack_id,
            framework=row.framework,
            control_id=row.control_id,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
        ): row
        for row in db.scalars(open_window_stmt).all()
    }

    event_at_expr = _run_item_event_expr()
    stmt = (
        select(Run, RunItem)
        .options(joinedload(Run.device))
        .join(RunItem, RunItem.run_id == Run.id)
        .where(
            Run.tenant_id == tenant_id,
            RunItem.tenant_id == tenant_id,
            Run.kind == RunKind.apply,
        )
        .order_by(Run.started_at.asc(), RunItem.ordinal.asc(), RunItem.id.asc())
    )
    if baseline_pack_id is not None:
        stmt = stmt.where(Run.policy_snapshot["policy_id"].as_string() == str(baseline_pack_id))
    if latest_event_at is not None:
        stmt = stmt.where(event_at_expr > latest_event_at)
    stmt = stmt.execution_options(yield_per=200)

    created = 0
    mutated = backfilled > 0
    for run, item in db.execute(stmt):
        policy_snapshot = run.policy_snapshot if isinstance(run.policy_snapshot, dict) else {}
        run_baseline_pack_id = _parse_uuid(policy_snapshot.get("policy_id"))
        if baseline_pack_id is not None and run_baseline_pack_id != baseline_pack_id:
            continue

        controls = _control_payload(db, run=run, item=item)
        if not controls:
            continue

        pre_state, post_state, remediation, validation = _record_payloads(item)
        event_at = _normalize_dt(item.ended_at or run.ended_at or item.started_at or run.started_at)
        for control in controls:
            framework = str(control.get("framework") or "").strip()
            control_id = str(control.get("control_id") or "").strip()
            if not framework or not control_id:
                continue
            record_key = (str(item.id), framework, control_id)
            if record_key in existing_keys:
                continue

            scope = _scope_key(
                device_id=run.device_id,
                baseline_pack_id=run_baseline_pack_id,
                framework=framework,
                control_id=control_id,
                resource_type=item.resource_type,
                resource_id=item.resource_id,
            )
            open_window = open_windows.get(scope)

            status: ProofRecordStatus | None = None
            if _run_item_noncompliant(item):
                status = ProofRecordStatus.noncompliant
            else:
                status = _run_item_closing_status(item, open_window is not None)
            if status is None:
                continue

            record = ProofRecord(
                tenant_id=tenant_id,
                source_run_id=run.id,
                source_run_item_id=item.id,
                device_id=run.device_id,
                device_key=getattr(run.device, "device_key", None),
                hostname=getattr(run.device, "hostname", None),
                baseline_pack_id=run_baseline_pack_id,
                baseline_pack_name=str(policy_snapshot.get("policy_name") or "").strip() or None,
                policy_id=run_baseline_pack_id,
                policy_name=str(policy_snapshot.get("policy_name") or "").strip() or None,
                framework=framework,
                control_id=control_id,
                control_title=str(control.get("title") or "").strip() or None,
                severity=str(control.get("severity") or "").strip() or None,
                resource_type=item.resource_type,
                resource_id=item.resource_id,
                status=status,
                event_at=event_at,
                source_run_started_at=run.started_at,
                source_run_ended_at=run.ended_at,
                pre_state_json=pre_state,
                post_state_json=post_state,
                remediation_json=remediation,
                validation_json=validation,
                source_evidence_json=dict(item.evidence or {}),
                links_json={
                    "run": f"/logs?tab=runs&runId={run.id}",
                    "evidence_json": f"/api/v1/admin/runs/{run.id}/evidence.json",
                },
            )
            try:
                with db.begin_nested():
                    db.add(record)
                    db.flush()
            except IntegrityError:
                record = _load_existing_proof_record(
                    db,
                    tenant_id=tenant_id,
                    source_run_item_id=item.id,
                    framework=framework,
                    control_id=control_id,
                )
                if record is None:
                    raise
            else:
                existing_keys.add(record_key)
                created += 1
                mutated = True

            if status == ProofRecordStatus.noncompliant:
                if open_window is None:
                    open_window = ExposureWindow(
                        tenant_id=tenant_id,
                        device_id=run.device_id,
                        device_key=getattr(run.device, "device_key", None),
                        hostname=getattr(run.device, "hostname", None),
                        baseline_pack_id=run_baseline_pack_id,
                        baseline_pack_name=str(policy_snapshot.get("policy_name") or "").strip()
                        or None,
                        framework=framework,
                        control_id=control_id,
                        control_title=str(control.get("title") or "").strip() or None,
                        severity=str(control.get("severity") or "").strip() or None,
                        resource_type=item.resource_type,
                        resource_id=item.resource_id,
                        status=ExposureWindowStatus.open,
                        first_noncompliant_at=event_at,
                        last_noncompliant_at=event_at,
                        latest_proof_record_id=record.id,
                        latest_status=status.value,
                    )
                    try:
                        with db.begin_nested():
                            db.add(open_window)
                            db.flush()
                    except IntegrityError:
                        open_window = _load_open_window(db, tenant_id=tenant_id, scope=scope)
                        if open_window is None:
                            raise
                    open_windows[scope] = open_window
                    mutated = True
                else:
                    open_window.last_noncompliant_at = event_at
                    open_window.latest_proof_record_id = record.id
                    open_window.latest_status = status.value
                    open_window.device_key = (
                        getattr(run.device, "device_key", None) or open_window.device_key
                    )
                    open_window.hostname = (
                        getattr(run.device, "hostname", None) or open_window.hostname
                    )
                    db.add(open_window)
                    mutated = True
            elif open_window is not None:
                open_window.status = ExposureWindowStatus.remediated
                open_window.remediated_at = event_at
                open_window.exposure_duration_seconds = max(
                    0,
                    int(
                        (
                            event_at - _normalize_dt(open_window.first_noncompliant_at)
                        ).total_seconds()
                    ),
                )
                open_window.latest_proof_record_id = record.id
                open_window.latest_status = status.value
                db.add(open_window)
                open_windows.pop(scope, None)
                mutated = True
            elif status == ProofRecordStatus.remediated:
                first_noncompliant_at = _same_run_closure_started_at(run, item, event_at)
                _window, window_created = _ensure_closed_window_for_proof_record(
                    db,
                    tenant_id=tenant_id,
                    record=record,
                    first_noncompliant_at=first_noncompliant_at,
                )
                if window_created:
                    mutated = True

    if mutated:
        db.commit()
    return created


def _exposure_record_lookup(
    db: Session, *, tenant_id: uuid.UUID
) -> tuple[dict[uuid.UUID, ExposureWindow], dict[tuple[str, str, str], ExposureWindow]]:
    by_latest_proof: dict[uuid.UUID, ExposureWindow] = {}
    by_scope: dict[tuple[str, str, str], ExposureWindow] = {}
    for row in db.scalars(
        select(ExposureWindow).where(ExposureWindow.tenant_id == tenant_id)
    ).all():
        if row.latest_proof_record_id:
            by_latest_proof[row.latest_proof_record_id] = row
        by_scope[(str(row.device_id or ""), row.framework, row.control_id)] = row
    return by_latest_proof, by_scope


def _proof_summary_model(
    tenant_id: uuid.UUID,
    row: ProofRecord,
    *,
    exposure: ExposureWindow | None,
) -> ProofRecordSummary:
    return ProofRecordSummary(
        proof_record_id=str(row.id),
        source_run_id=str(row.source_run_id) if row.source_run_id else None,
        source_run_item_id=str(row.source_run_item_id) if row.source_run_item_id else None,
        device_id=str(row.device_id) if row.device_id else None,
        device_key=row.device_key,
        hostname=row.hostname,
        baseline_pack_id=str(row.baseline_pack_id) if row.baseline_pack_id else None,
        baseline_pack_name=row.baseline_pack_name,
        policy_id=str(row.policy_id) if row.policy_id else None,
        policy_name=row.policy_name,
        framework=row.framework,
        control_id=row.control_id,
        control_title=row.control_title,
        severity=row.severity,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        status=row.status.value,
        event_at=row.event_at,
        exposure_window_id=str(exposure.id) if exposure else None,
        exposure_window_status=exposure.status.value if exposure else None,
        exposure_duration_seconds=exposure.exposure_duration_seconds if exposure else None,
        links=_build_links(tenant_id, row),
    )


def list_proof_records(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID | None = None,
    framework: str | None = None,
    device_id: uuid.UUID | None = None,
    status: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
    materialize: bool = True,
) -> ProofRecordListResponse:
    if materialize:
        materialize_proof_of_control(db, tenant_id=tenant_id, baseline_pack_id=baseline_pack_id)
    stmt = select(ProofRecord).where(ProofRecord.tenant_id == tenant_id)
    if baseline_pack_id is not None:
        stmt = stmt.where(ProofRecord.baseline_pack_id == baseline_pack_id)
    if framework:
        stmt = stmt.where(ProofRecord.framework == framework)
    if device_id is not None:
        stmt = stmt.where(ProofRecord.device_id == device_id)
    if status:
        stmt = stmt.where(ProofRecord.status == status)
    if start_date is not None:
        stmt = stmt.where(ProofRecord.event_at >= start_date)
    if end_date is not None:
        stmt = stmt.where(ProofRecord.event_at <= end_date)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(stmt.order_by(ProofRecord.event_at.desc()).offset(offset).limit(limit)).all()
    )
    by_latest_proof, by_scope = _exposure_record_lookup(db, tenant_id=tenant_id)
    items = [
        _proof_summary_model(
            tenant_id,
            row,
            exposure=by_latest_proof.get(row.id)
            or by_scope.get((str(row.device_id or ""), row.framework, row.control_id)),
        )
        for row in rows
    ]
    summary = {
        "noncompliant": sum(1 for row in rows if row.status == ProofRecordStatus.noncompliant),
        "remediated": sum(1 for row in rows if row.status == ProofRecordStatus.remediated),
        "validated_compliant": sum(
            1 for row in rows if row.status == ProofRecordStatus.validated_compliant
        ),
    }
    return ProofRecordListResponse(
        items=items, total=total, limit=limit, offset=offset, summary=summary
    )


def get_proof_record(
    db: Session, *, tenant_id: uuid.UUID, proof_record_id: uuid.UUID
) -> ProofRecordDetail | None:
    row = db.scalar(
        select(ProofRecord).where(
            ProofRecord.tenant_id == tenant_id, ProofRecord.id == proof_record_id
        )
    )
    if row is None:
        return None
    by_latest_proof, by_scope = _exposure_record_lookup(db, tenant_id=tenant_id)
    exposure = by_latest_proof.get(row.id) or by_scope.get(
        (str(row.device_id or ""), row.framework, row.control_id)
    )
    summary = _proof_summary_model(tenant_id, row, exposure=exposure)
    return ProofRecordDetail(
        **summary.model_dump(),
        source_run_started_at=row.source_run_started_at,
        source_run_ended_at=row.source_run_ended_at,
        pre_state=dict(row.pre_state_json or {}),
        post_state=dict(row.post_state_json or {}),
        remediation=dict(row.remediation_json or {}),
        validation=dict(row.validation_json or {}),
        source_evidence=dict(row.source_evidence_json or {}),
    )


def list_exposure_windows(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID | None = None,
    framework: str | None = None,
    device_id: uuid.UUID | None = None,
    status: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
    materialize: bool = True,
) -> ExposureWindowListResponse:
    if materialize:
        materialize_proof_of_control(db, tenant_id=tenant_id, baseline_pack_id=baseline_pack_id)
    stmt = select(ExposureWindow).where(ExposureWindow.tenant_id == tenant_id)
    if baseline_pack_id is not None:
        stmt = stmt.where(ExposureWindow.baseline_pack_id == baseline_pack_id)
    if framework:
        stmt = stmt.where(ExposureWindow.framework == framework)
    if device_id is not None:
        stmt = stmt.where(ExposureWindow.device_id == device_id)
    if status:
        stmt = stmt.where(ExposureWindow.status == status)
    if start_date is not None:
        stmt = stmt.where(
            or_(
                ExposureWindow.remediated_at.is_(None),
                ExposureWindow.remediated_at >= start_date,
            )
        )
    if end_date is not None:
        stmt = stmt.where(ExposureWindow.first_noncompliant_at <= end_date)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(ExposureWindow.updated_at.desc()).offset(offset).limit(limit)
        ).all()
    )
    proof_by_id = {
        row.id: row
        for row in db.scalars(
            select(ProofRecord).where(
                ProofRecord.tenant_id == tenant_id,
                ProofRecord.id.in_(
                    [x.latest_proof_record_id for x in rows if x.latest_proof_record_id]
                ),
            )
        ).all()
    }
    items = [
        ExposureWindowSummary(
            exposure_window_id=str(row.id),
            device_id=str(row.device_id) if row.device_id else None,
            device_key=row.device_key,
            hostname=row.hostname,
            baseline_pack_id=str(row.baseline_pack_id) if row.baseline_pack_id else None,
            baseline_pack_name=row.baseline_pack_name,
            framework=row.framework,
            control_id=row.control_id,
            control_title=row.control_title,
            severity=row.severity,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            status=row.status.value,
            first_noncompliant_at=row.first_noncompliant_at,
            last_noncompliant_at=row.last_noncompliant_at,
            remediated_at=row.remediated_at,
            exposure_duration_seconds=row.exposure_duration_seconds,
            latest_status=row.latest_status,
            latest_proof_record_id=str(row.latest_proof_record_id)
            if row.latest_proof_record_id
            else None,
            latest_run_id=str(proof_by_id[row.latest_proof_record_id].source_run_id)
            if row.latest_proof_record_id
            and row.latest_proof_record_id in proof_by_id
            and proof_by_id[row.latest_proof_record_id].source_run_id
            else None,
            links={
                "proof_record": (
                    f"/api/v1/tenants/{tenant_id}/proof-of-control/records/{row.latest_proof_record_id}"
                    if row.latest_proof_record_id
                    else None
                ),
                "run": (
                    f"/logs?tab=runs&runId={proof_by_id[row.latest_proof_record_id].source_run_id}"
                    if row.latest_proof_record_id
                    and row.latest_proof_record_id in proof_by_id
                    and proof_by_id[row.latest_proof_record_id].source_run_id
                    else None
                ),
            },
        )
        for row in rows
    ]
    summary = {
        "open": sum(1 for row in rows if row.status == ExposureWindowStatus.open),
        "remediated": sum(1 for row in rows if row.status == ExposureWindowStatus.remediated),
        "waived": sum(1 for row in rows if row.status == ExposureWindowStatus.waived),
    }
    return ExposureWindowListResponse(
        items=items, total=total, limit=limit, offset=offset, summary=summary
    )


def list_run_proof_records(
    db: Session, *, tenant_id: uuid.UUID, run_id: uuid.UUID
) -> list[ProofRecordSummary]:
    rows = list(
        db.scalars(
            select(ProofRecord)
            .where(ProofRecord.tenant_id == tenant_id, ProofRecord.source_run_id == run_id)
            .order_by(
                ProofRecord.event_at.asc(),
                ProofRecord.framework.asc(),
                ProofRecord.control_id.asc(),
            )
        ).all()
    )
    by_latest_proof, by_scope = _exposure_record_lookup(db, tenant_id=tenant_id)
    return [
        _proof_summary_model(
            tenant_id,
            row,
            exposure=by_latest_proof.get(row.id)
            or by_scope.get((str(row.device_id or ""), row.framework, row.control_id)),
        )
        for row in rows
    ]


def current_device_exposures(
    db: Session, *, tenant_id: uuid.UUID, device_id: uuid.UUID
) -> list[ExposureWindowSummary]:
    response = list_exposure_windows(
        db,
        tenant_id=tenant_id,
        device_id=device_id,
        limit=50,
        offset=0,
        materialize=False,
    )
    return response.items


def create_proof_export(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    start_date: datetime,
    end_date: datetime,
    framework: str | None = None,
    device_id: uuid.UUID | None = None,
    status: str | None = None,
) -> ComplianceReportExportResponse:
    materialize_proof_of_control(db, tenant_id=tenant_id, baseline_pack_id=baseline_pack_id)
    windows = list_exposure_windows(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        framework=framework,
        device_id=device_id,
        status=status,
        start_date=start_date,
        end_date=end_date,
        limit=5000,
        offset=0,
        materialize=False,
    ).items
    records = list_proof_records(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        framework=framework,
        device_id=device_id,
        status=None,
        start_date=start_date,
        end_date=end_date,
        limit=10000,
        offset=0,
        materialize=False,
    ).items

    export = EvidenceExport(
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        month_start=datetime(start_date.year, start_date.month, 1, tzinfo=UTC),
        include_exceptions=True,
        status=EvidenceExportStatus.running,
        requested_by="proof_of_control",
        expires_at=_utc_now(),
        filters_json={
            "report_slug": "proof-of-control",
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "framework": framework,
            "device_id": str(device_id) if device_id else None,
            "status": status,
        },
    )
    db.add(export)
    db.commit()
    db.refresh(export)

    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(
        [
            "ExposureOpenedAt",
            "ExposureClosedAt",
            "DeviceName",
            "DeviceKey",
            "PolicyName",
            "Framework",
            "ControlId",
            "ControlTitle",
            "Severity",
            "Status",
            "ExposureDurationSeconds",
            "EvidenceId",
            "RunId",
            "ResourceType",
            "ResourceId",
        ]
    )
    for row in windows:
        writer.writerow(
            [
                row.first_noncompliant_at.isoformat(),
                row.remediated_at.isoformat() if row.remediated_at else "",
                row.hostname or "",
                row.device_key or "",
                row.baseline_pack_name or "",
                row.framework,
                row.control_id,
                row.control_title or "",
                row.severity or "",
                row.status,
                row.exposure_duration_seconds or "",
                row.latest_proof_record_id or "",
                row.latest_run_id or "",
                row.resource_type,
                row.resource_id,
            ]
        )

    manifest = {
        "schema_version": 1,
        "type": "proof-of-control",
        "generated_at": _utc_now().isoformat(),
        "window": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
        "filters": export.filters_json,
        "files": ["proof_of_control.csv", "proof_records.json", "manifest.json"],
    }

    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("proof_of_control.csv", csv_buf.getvalue().encode("utf-8"))
        zf.writestr(
            "proof_records.json",
            json.dumps({"items": [item.model_dump(mode="json") for item in records]}, indent=2),
        )
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
    payload = bundle.getvalue()
    filename = f"proof-of-control-{export.id}.zip"
    try:
        stored = get_report_export_storage().store_export(
            export_id=export.id,
            tenant_id=tenant_id,
            report_type="proof-of-control",
            payload=payload,
            filename=filename,
            content_type="application/zip",
        )
        export.storage_backend = stored.storage_backend
        export.object_key = stored.object_key
        export.file_path = stored.file_path
        export.content_type = stored.content_type
        export.file_size_bytes = stored.file_size_bytes
        export.checksum_sha256 = stored.checksum_sha256
        export.status = EvidenceExportStatus.completed
        export.completed_at = _utc_now()
        retention_days = max(1, int(settings.report_export_retention_days))
        export.expires_at = _utc_now() + timedelta(days=retention_days)
        export.error = None
    except Exception as exc:
        export.status = EvidenceExportStatus.failed
        export.error = str(exc)
    db.add(export)
    db.commit()
    if export.status != EvidenceExportStatus.completed:
        raise RuntimeError(export.error or "failed to persist proof export bundle")
    return ComplianceReportExportResponse(
        export_id=str(export.id),
        status="completed",
        download_url=f"/api/v1/tenants/{tenant_id}/proof-of-control/exports/{export.id}/download",
        content_type=export.content_type,
        file_size_bytes=export.file_size_bytes,
        checksum_sha256=export.checksum_sha256,
        expires_at=export.expires_at,
        filters_json=dict(export.filters_json or {}),
    )


def list_proof_exports(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID | None = None,
    limit: int = 20,
    offset: int = 0,
) -> ComplianceReportExportListResponse:
    stmt = select(EvidenceExport).where(
        EvidenceExport.tenant_id == tenant_id,
        EvidenceExport.requested_by == "proof_of_control",
    )
    if baseline_pack_id is not None:
        stmt = stmt.where(EvidenceExport.baseline_pack_id == baseline_pack_id)
    all_rows = list(db.scalars(stmt.order_by(EvidenceExport.created_at.desc())).all())
    page_rows = all_rows[offset : offset + limit]
    return ComplianceReportExportListResponse(
        items=[
            ComplianceReportExportListItem(
                export_id=str(row.id),
                baseline_pack_id=str(row.baseline_pack_id),
                status=getattr(row.status, "value", str(row.status)),
                include_exceptions=bool(row.include_exceptions),
                requested_by=row.requested_by,
                created_at=row.created_at,
                completed_at=row.completed_at,
                download_url=f"/api/v1/tenants/{tenant_id}/proof-of-control/exports/{row.id}/download",
                content_type=row.content_type,
                file_size_bytes=row.file_size_bytes,
                checksum_sha256=row.checksum_sha256,
                expires_at=row.expires_at,
                filters_json=dict(row.filters_json or {}),
            )
            for row in page_rows
        ],
        total=len(all_rows),
        limit=limit,
        offset=offset,
    )
