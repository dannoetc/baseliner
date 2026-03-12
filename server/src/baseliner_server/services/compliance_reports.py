from __future__ import annotations

import csv
import io
import json
import logging
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.db.models import (
    ComplianceException,
    ComplianceExceptionStatus,
    ComplianceJob,
    ComplianceJobStatus,
    ComplianceJobType,
    EvidenceExport,
    EvidenceExportStatus,
    Policy,
    Run,
    RunItem,
)
from baseliner_server.schemas.compliance_reports import (
    ComplianceDevicePostureTrendResponse,
    ComplianceReportExportListItem,
    ComplianceReportExportListResponse,
    ComplianceReportExportResponse,
    ComplianceScorecardResponse,
    ComplianceTrendPoint,
    ComplianceWaiverAgingResponse,
    WaiverAgingBucket,
    WaiverControlAgingItem,
)
from baseliner_server.services.compliance_jobs import (
    REPORTING_SNAPSHOT_REQUESTED_BY,
    enqueue_snapshot_job,
)
from baseliner_server.services.report_export_storage import get_report_export_storage

logger = logging.getLogger(__name__)


@dataclass
class _ReportState:
    generated_at: datetime
    data_as_of: datetime | None
    freshness_state: str
    snapshot_source: str | None


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _normalize_as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _validate_policy_exists(
    db: Session, *, tenant_id: uuid.UUID, baseline_pack_id: uuid.UUID
) -> None:
    policy = db.scalar(
        select(Policy.id).where(Policy.id == baseline_pack_id, Policy.tenant_id == tenant_id)
    )
    if policy is None:
        raise ValueError("baseline pack not found")


def _snapshot_as_of_from_payload(payload: dict[str, Any]) -> datetime | None:
    raw = payload.get("as_of")
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return _normalize_as_utc(datetime.fromisoformat(raw.strip()))
    except Exception:
        return None


def _trend_point_from_snapshot(
    snapshot: dict[str, Any], *, date_key: str
) -> ComplianceTrendPoint | None:
    control_rows = snapshot.get("control_summary")
    device_rows = snapshot.get("device_summary")
    if not isinstance(control_rows, list) or not isinstance(device_rows, list):
        return None

    controls_total = len(control_rows)
    controls_compliant = 0
    for item in control_rows:
        if not isinstance(item, dict):
            continue
        noncompliant = int(item.get("noncompliant") or 0)
        unknown = int(item.get("unknown") or 0)
        if noncompliant == 0 and unknown == 0:
            controls_compliant += 1
    control_pass_rate = (
        round((controls_compliant / controls_total) * 100.0, 2) if controls_total > 0 else 0.0
    )

    devices_compliant = 0
    devices_noncompliant = 0
    devices_unknown = 0
    for device in device_rows:
        if not isinstance(device, dict):
            continue
        controls = device.get("controls")
        if not isinstance(controls, list):
            continue
        statuses = [
            str(item.get("status") or "").lower() for item in controls if isinstance(item, dict)
        ]
        if any(status == "noncompliant" for status in statuses):
            devices_noncompliant += 1
        elif statuses and all(status in {"compliant", "waived"} for status in statuses):
            devices_compliant += 1
        else:
            devices_unknown += 1

    return ComplianceTrendPoint(
        date=date_key,
        devices_compliant=devices_compliant,
        devices_noncompliant=devices_noncompliant,
        devices_unknown=devices_unknown,
        control_pass_rate=control_pass_rate,
    )


def _state_from_job(job: ComplianceJob) -> _ReportState:
    payload = dict(job.request_payload or {})
    return _ReportState(
        generated_at=_normalize_as_utc(job.completed_at) or _utc_now(),
        data_as_of=_snapshot_as_of_from_payload(payload),
        freshness_state="fresh",
        snapshot_source="precomputed",
    )


def _find_completed_snapshot_jobs(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    framework: str | None,
    severity: str | None,
    include_exceptions: bool,
) -> list[ComplianceJob]:
    jobs = db.scalars(
        select(ComplianceJob).where(
            ComplianceJob.tenant_id == tenant_id,
            ComplianceJob.job_type == ComplianceJobType.snapshot,
            ComplianceJob.status == ComplianceJobStatus.completed,
        )
    ).all()

    matched: list[ComplianceJob] = []
    for job in jobs:
        payload = dict(job.request_payload or {})
        if str(payload.get("baseline_pack_id") or "") != str(baseline_pack_id):
            continue
        payload_framework = payload.get("framework")
        payload_severity = payload.get("severity")
        payload_include_exceptions = bool(payload.get("include_exceptions", True))
        if (payload_framework or None) != framework:
            continue
        if (payload_severity or None) != severity:
            continue
        if payload_include_exceptions != include_exceptions:
            continue
        matched.append(job)
    matched.sort(
        key=lambda job: (
            (_normalize_as_utc(job.completed_at) or _utc_now()),
            (
                _snapshot_as_of_from_payload(dict(job.request_payload or {}))
                or datetime.min.replace(tzinfo=UTC)
            ),
        ),
        reverse=True,
    )
    return matched


def _matching_snapshot_job_exists(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    framework: str | None,
    severity: str | None,
    include_exceptions: bool,
    reporting_snapshot_date: str,
) -> bool:
    jobs = db.scalars(
        select(ComplianceJob).where(
            ComplianceJob.tenant_id == tenant_id,
            ComplianceJob.job_type == ComplianceJobType.snapshot,
            ComplianceJob.status.in_(
                [
                    ComplianceJobStatus.pending,
                    ComplianceJobStatus.running,
                    ComplianceJobStatus.completed,
                ]
            ),
        )
    ).all()
    for job in jobs:
        payload = dict(job.request_payload or {})
        if str(payload.get("baseline_pack_id") or "") != str(baseline_pack_id):
            continue
        if (payload.get("framework") or None) != framework:
            continue
        if (payload.get("severity") or None) != severity:
            continue
        if bool(payload.get("include_exceptions", True)) != include_exceptions:
            continue
        if str(payload.get("reporting_snapshot_date") or "").strip() != reporting_snapshot_date:
            continue
        return True
    return False


def _enqueue_filtered_snapshot_backfill(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    framework: str | None,
    severity: str | None,
    include_exceptions: bool,
    missing_days: list[datetime],
) -> None:
    if not missing_days:
        return
    max_enqueues = max(1, int(settings.compliance_reporting_max_enqueues_per_cycle))
    enqueued = 0
    for snapshot_day in missing_days:
        if enqueued >= max_enqueues:
            break
        day_key = snapshot_day.date().isoformat()
        if _matching_snapshot_job_exists(
            db,
            tenant_id=tenant_id,
            baseline_pack_id=baseline_pack_id,
            framework=framework,
            severity=severity,
            include_exceptions=include_exceptions,
            reporting_snapshot_date=day_key,
        ):
            continue
        as_of = datetime(
            snapshot_day.year,
            snapshot_day.month,
            snapshot_day.day,
            23,
            59,
            59,
            tzinfo=UTC,
        )
        try:
            enqueue_snapshot_job(
                db,
                tenant_id=tenant_id,
                requested_by=REPORTING_SNAPSHOT_REQUESTED_BY,
                payload={
                    "baseline_pack_id": str(baseline_pack_id),
                    "as_of": as_of.isoformat(),
                    "framework": framework,
                    "severity": severity,
                    "include_exceptions": include_exceptions,
                    "device_group": None,
                    "device_ids": None,
                    "level": "both",
                    "page": 1,
                    "per_page": 100000,
                    "reporting_snapshot_date": day_key,
                },
            )
            enqueued += 1
        except Exception:
            logger.exception("Failed to enqueue filtered compliance snapshot backfill")
            break


def _placeholder_scorecard(
    *, baseline_pack_id: uuid.UUID, freshness_state: str
) -> ComplianceScorecardResponse:
    now = _utc_now()
    return ComplianceScorecardResponse(
        baseline_pack_id=str(baseline_pack_id),
        generated_at=now,
        data_as_of=None,
        freshness_state=freshness_state,  # type: ignore[arg-type]
        snapshot_source=None,
        controls_total=0,
        controls_compliant=0,
        controls_noncompliant=0,
        controls_unknown=0,
        controls_waived=0,
        control_pass_rate=0.0,
        devices_total=0,
        devices_compliant=0,
        devices_at_risk=0,
        devices_unknown=0,
    )


def _scorecard_from_snapshot_dict(
    snapshot: dict[str, Any],
    *,
    baseline_pack_id: uuid.UUID,
    state: _ReportState,
) -> ComplianceScorecardResponse:
    control_rows = snapshot.get("control_summary")
    device_rows = snapshot.get("device_summary")
    if not isinstance(control_rows, list) or not isinstance(device_rows, list):
        raise ValueError("invalid compliance snapshot payload")

    controls_total = len(control_rows)
    controls_compliant = 0
    controls_noncompliant = 0
    controls_unknown = 0
    controls_waived = 0
    for item in control_rows:
        if not isinstance(item, dict):
            continue
        noncompliant = int(item.get("noncompliant") or 0)
        unknown = int(item.get("unknown") or 0)
        exceptions = int(item.get("exceptions") or 0)
        controls_waived += exceptions
        if noncompliant > 0:
            controls_noncompliant += 1
        elif unknown > 0:
            controls_unknown += 1
        else:
            controls_compliant += 1

    devices_compliant = 0
    devices_at_risk = 0
    devices_unknown = 0
    for device in device_rows:
        if not isinstance(device, dict):
            continue
        controls = device.get("controls")
        if not isinstance(controls, list):
            continue
        statuses = [
            str(item.get("status") or "").lower() for item in controls if isinstance(item, dict)
        ]
        if any(status == "noncompliant" for status in statuses):
            devices_at_risk += 1
        elif statuses and all(status in {"compliant", "waived"} for status in statuses):
            devices_compliant += 1
        else:
            devices_unknown += 1

    control_pass_rate = (
        round((controls_compliant / controls_total) * 100.0, 2) if controls_total > 0 else 0.0
    )
    return ComplianceScorecardResponse(
        baseline_pack_id=str(baseline_pack_id),
        generated_at=state.generated_at,
        data_as_of=state.data_as_of,
        freshness_state=state.freshness_state,  # type: ignore[arg-type]
        snapshot_source=state.snapshot_source,  # type: ignore[arg-type]
        controls_total=controls_total,
        controls_compliant=controls_compliant,
        controls_noncompliant=controls_noncompliant,
        controls_unknown=controls_unknown,
        controls_waived=controls_waived,
        control_pass_rate=control_pass_rate,
        devices_total=devices_compliant + devices_at_risk + devices_unknown,
        devices_compliant=devices_compliant,
        devices_at_risk=devices_at_risk,
        devices_unknown=devices_unknown,
    )


def build_compliance_scorecard(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    framework: str | None = None,
    severity: str | None = None,
    include_exceptions: bool = True,
) -> ComplianceScorecardResponse:
    _validate_policy_exists(db, tenant_id=tenant_id, baseline_pack_id=baseline_pack_id)
    matched_jobs = _find_completed_snapshot_jobs(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        framework=framework,
        severity=severity,
        include_exceptions=include_exceptions,
    )
    if matched_jobs:
        latest = matched_jobs[0]
        snapshot = dict(latest.result_payload or {}).get("snapshot")
        if isinstance(snapshot, dict):
            return _scorecard_from_snapshot_dict(
                snapshot,
                baseline_pack_id=baseline_pack_id,
                state=_state_from_job(latest),
            )

    _enqueue_filtered_snapshot_backfill(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        framework=framework,
        severity=severity,
        include_exceptions=include_exceptions,
        missing_days=[_utc_now()],
    )
    return _placeholder_scorecard(
        baseline_pack_id=baseline_pack_id,
        freshness_state="building",
    )


def build_device_posture_trend(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    window_days: int,
    framework: str | None = None,
    severity: str | None = None,
    include_exceptions: bool = True,
) -> ComplianceDevicePostureTrendResponse:
    _validate_policy_exists(db, tenant_id=tenant_id, baseline_pack_id=baseline_pack_id)
    window_days = max(1, min(365, int(window_days)))
    today = _utc_now().date()

    points: list[ComplianceTrendPoint] = []
    precomputed_by_day: dict[str, ComplianceTrendPoint] = {}
    matched_jobs = _find_completed_snapshot_jobs(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        framework=framework,
        severity=severity,
        include_exceptions=include_exceptions,
    )
    for job in matched_jobs:
        payload = dict(job.request_payload or {})
        snapshot_day_key = str(payload.get("reporting_snapshot_date") or "").strip()
        if not snapshot_day_key:
            continue
        snapshot = dict(job.result_payload or {}).get("snapshot")
        if not isinstance(snapshot, dict):
            continue
        point = _trend_point_from_snapshot(snapshot, date_key=snapshot_day_key)
        if point is not None:
            precomputed_by_day[snapshot_day_key] = point

    day_sequence = [
        datetime.combine(
            today - timedelta(days=(window_days - idx - 1)), datetime.min.time(), tzinfo=UTC
        )
        for idx in range(window_days)
    ]
    missing_days = [day for day in day_sequence if day.date().isoformat() not in precomputed_by_day]
    _enqueue_filtered_snapshot_backfill(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        framework=framework,
        severity=severity,
        include_exceptions=include_exceptions,
        missing_days=missing_days,
    )

    latest_known: ComplianceTrendPoint | None = None
    stale = False
    for snapshot_day in day_sequence:
        day_key = snapshot_day.date().isoformat()
        point = precomputed_by_day.get(day_key)
        if point is not None:
            latest_known = point
            points.append(point)
            continue
        stale = True
        if latest_known is not None:
            points.append(
                ComplianceTrendPoint(
                    date=day_key,
                    devices_compliant=latest_known.devices_compliant,
                    devices_noncompliant=latest_known.devices_noncompliant,
                    devices_unknown=latest_known.devices_unknown,
                    control_pass_rate=latest_known.control_pass_rate,
                )
            )
        else:
            points.append(
                ComplianceTrendPoint(
                    date=day_key,
                    devices_compliant=0,
                    devices_noncompliant=0,
                    devices_unknown=0,
                    control_pass_rate=0.0,
                )
            )

    latest_completed_job = matched_jobs[0] if matched_jobs else None
    freshness_state = "stale" if stale else "fresh"
    if stale:
        freshness_state = "building"

    return ComplianceDevicePostureTrendResponse(
        baseline_pack_id=str(baseline_pack_id),
        generated_at=(
            _normalize_as_utc(latest_completed_job.completed_at)
            if latest_completed_job
            else _utc_now()
        )
        or _utc_now(),
        data_as_of=(
            _snapshot_as_of_from_payload(dict(latest_completed_job.request_payload or {}))
            if latest_completed_job is not None
            else None
        ),
        freshness_state=freshness_state,  # type: ignore[arg-type]
        snapshot_source=("precomputed" if matched_jobs else None),  # type: ignore[arg-type]
        window_days=window_days,
        points=points,
    )


def build_waiver_aging(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
) -> ComplianceWaiverAgingResponse:
    _validate_policy_exists(db, tenant_id=tenant_id, baseline_pack_id=baseline_pack_id)
    now = _utc_now()
    days_7 = now + timedelta(days=7)
    days_30 = now + timedelta(days=30)

    rows = list(
        db.scalars(
            select(ComplianceException).where(
                ComplianceException.tenant_id == tenant_id,
                ComplianceException.baseline_pack_id == baseline_pack_id,
                ComplianceException.status == ComplianceExceptionStatus.approved,
            )
        ).all()
    )

    active_total = 0
    expiring_7d = 0
    expiring_30d = 0
    expired_open = 0
    control_buckets: dict[tuple[str, str], dict[str, int]] = {}

    for row in rows:
        key = (row.framework, row.control_id)
        agg = control_buckets.setdefault(
            key,
            {"active": 0, "expiring_7d": 0, "expiring_30d": 0, "expired_open": 0},
        )

        expiry = _normalize_as_utc(row.expires_at)
        if expiry is None or expiry > now:
            active_total += 1
            agg["active"] += 1
        if expiry is not None and now < expiry <= days_7:
            expiring_7d += 1
            agg["expiring_7d"] += 1
        if expiry is not None and now < expiry <= days_30:
            expiring_30d += 1
            agg["expiring_30d"] += 1
        if expiry is not None and expiry <= now:
            expired_open += 1
            agg["expired_open"] += 1

    controls = [
        WaiverControlAgingItem(
            framework=framework,
            control_id=control_id,
            active=stats["active"],
            expiring_7d=stats["expiring_7d"],
            expiring_30d=stats["expiring_30d"],
            expired_open=stats["expired_open"],
        )
        for (framework, control_id), stats in sorted(control_buckets.items())
    ]

    buckets = [
        WaiverAgingBucket(bucket="active", count=active_total),
        WaiverAgingBucket(bucket="expiring_7d", count=expiring_7d),
        WaiverAgingBucket(bucket="expiring_30d", count=expiring_30d),
        WaiverAgingBucket(bucket="expired_open", count=expired_open),
    ]

    return ComplianceWaiverAgingResponse(
        baseline_pack_id=str(baseline_pack_id),
        generated_at=now,
        data_as_of=now,
        freshness_state="fresh",
        snapshot_source="live_fallback",
        active_total=active_total,
        expiring_7d=expiring_7d,
        expiring_30d=expiring_30d,
        expired_open=expired_open,
        buckets=buckets,
        controls=controls,
    )


def _csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return output.getvalue().encode("utf-8")


def _build_evidence_rows(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    window_days: int,
) -> list[dict[str, Any]]:
    cutoff = _utc_now() - timedelta(days=window_days)
    run_rows = list(
        db.execute(
            select(Run, RunItem)
            .join(RunItem, RunItem.run_id == Run.id)
            .where(
                and_(
                    Run.tenant_id == tenant_id,
                    RunItem.tenant_id == tenant_id,
                    Run.started_at >= cutoff,
                )
            )
            .order_by(Run.started_at.desc())
        ).all()
    )

    rows: list[dict[str, Any]] = []
    for run, item in run_rows:
        policy_snapshot = run.policy_snapshot or {}
        if str(policy_snapshot.get("policy_id") or "") != str(baseline_pack_id):
            continue
        rows.append(
            {
                "run_id": str(run.id),
                "run_item_id": str(item.id),
                "device_id": str(run.device_id),
                "started_at": run.started_at.isoformat() if run.started_at else None,
                "resource_type": item.resource_type,
                "resource_id": item.resource_id,
                "compliant_after": item.compliant_after,
                "changed": item.changed,
                "controls": item.controls_json or [],
                "evidence": item.evidence or {},
            }
        )
    return rows


def create_compliance_report_export(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    window_days: int,
    report_slug: str = "compliance-posture",
    framework: str | None = None,
    severity: str | None = None,
    include_exceptions: bool = True,
    filters_json: dict[str, Any] | None = None,
) -> ComplianceReportExportResponse:
    scorecard = build_compliance_scorecard(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        framework=framework,
        severity=severity,
        include_exceptions=include_exceptions,
    )
    trend = build_device_posture_trend(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        window_days=window_days,
        framework=framework,
        severity=severity,
        include_exceptions=include_exceptions,
    )
    waiver = build_waiver_aging(db, tenant_id=tenant_id, baseline_pack_id=baseline_pack_id)
    evidence_rows = _build_evidence_rows(
        db,
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        window_days=window_days,
    )

    export = EvidenceExport(
        tenant_id=tenant_id,
        baseline_pack_id=baseline_pack_id,
        month_start=datetime(_utc_now().year, _utc_now().month, 1, tzinfo=UTC),
        include_exceptions=include_exceptions,
        status=EvidenceExportStatus.running,
        requested_by="reports",
        expires_at=_utc_now() + timedelta(days=settings.report_export_retention_days),
        filters_json=(
            dict(filters_json)
            if filters_json is not None
            else {
                "report_slug": report_slug,
                "window_days": window_days,
                "framework": framework,
                "severity": severity,
                "include_exceptions": include_exceptions,
            }
        ),
    )
    db.add(export)
    db.commit()
    db.refresh(export)

    manifest = {
        "schema_version": 1,
        "type": "compliance-report",
        "generated_at": _utc_now().isoformat(),
        "baseline_pack_id": str(baseline_pack_id),
        "window_days": window_days,
        "files": [
            "scorecard.csv",
            "device_posture_trend.csv",
            "waiver_aging.csv",
            "evidence.json",
            "manifest.json",
        ],
    }

    scorecard_csv = _csv_bytes(
        [
            "baseline_pack_id",
            "generated_at",
            "controls_total",
            "controls_compliant",
            "controls_noncompliant",
            "controls_unknown",
            "controls_waived",
            "control_pass_rate",
            "devices_total",
            "devices_compliant",
            "devices_at_risk",
            "devices_unknown",
        ],
        [
            [
                scorecard.baseline_pack_id,
                scorecard.generated_at.isoformat(),
                scorecard.controls_total,
                scorecard.controls_compliant,
                scorecard.controls_noncompliant,
                scorecard.controls_unknown,
                scorecard.controls_waived,
                scorecard.control_pass_rate,
                scorecard.devices_total,
                scorecard.devices_compliant,
                scorecard.devices_at_risk,
                scorecard.devices_unknown,
            ]
        ],
    )

    trend_csv = _csv_bytes(
        [
            "date",
            "devices_compliant",
            "devices_noncompliant",
            "devices_unknown",
            "control_pass_rate",
        ],
        [
            [
                point.date,
                point.devices_compliant,
                point.devices_noncompliant,
                point.devices_unknown,
                point.control_pass_rate,
            ]
            for point in trend.points
        ],
    )

    waiver_csv = _csv_bytes(
        ["framework", "control_id", "active", "expiring_7d", "expiring_30d", "expired_open"],
        [
            [c.framework, c.control_id, c.active, c.expiring_7d, c.expiring_30d, c.expired_open]
            for c in waiver.controls
        ],
    )

    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("scorecard.csv", scorecard_csv)
        zf.writestr("device_posture_trend.csv", trend_csv)
        zf.writestr("waiver_aging.csv", waiver_csv)
        zf.writestr("evidence.json", json.dumps({"items": evidence_rows}, indent=2))
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
    payload = bundle.getvalue()
    filename = f"compliance-report-{export.id}.zip"
    try:
        stored = get_report_export_storage().store_export(
            export_id=export.id,
            tenant_id=tenant_id,
            report_type="compliance",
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
        export.error = None
    except Exception as exc:
        export.status = EvidenceExportStatus.failed
        export.error = str(exc)
    db.add(export)
    db.commit()
    if export.status != EvidenceExportStatus.completed:
        raise RuntimeError(export.error or "failed to persist compliance export bundle")

    return ComplianceReportExportResponse(
        export_id=str(export.id),
        status="completed",
        download_url=f"/api/v1/tenants/{tenant_id}/reports/compliance/exports/{export.id}/download",
        content_type=export.content_type,
        file_size_bytes=export.file_size_bytes,
        checksum_sha256=export.checksum_sha256,
        expires_at=export.expires_at,
        filters_json=dict(export.filters_json or {}),
    )


def list_compliance_report_exports(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID | None = None,
    limit: int = 20,
    offset: int = 0,
) -> ComplianceReportExportListResponse:
    limit = max(1, min(200, int(limit)))
    offset = max(0, int(offset))
    stmt = select(EvidenceExport).where(EvidenceExport.tenant_id == tenant_id)
    if baseline_pack_id is not None:
        stmt = stmt.where(EvidenceExport.baseline_pack_id == baseline_pack_id)

    all_rows = list(db.scalars(stmt.order_by(EvidenceExport.created_at.desc())).all())
    page_rows = all_rows[offset : offset + limit]
    items = [
        ComplianceReportExportListItem(
            export_id=str(row.id),
            baseline_pack_id=str(row.baseline_pack_id),
            status=getattr(row.status, "value", str(row.status)),
            include_exceptions=bool(row.include_exceptions),
            requested_by=row.requested_by,
            created_at=row.created_at,
            completed_at=row.completed_at,
            download_url=(
                f"/api/v1/tenants/{tenant_id}/reports/compliance/exports/{row.id}/download"
            ),
            content_type=row.content_type,
            file_size_bytes=row.file_size_bytes,
            checksum_sha256=row.checksum_sha256,
            expires_at=row.expires_at,
            filters_json=dict(row.filters_json or {}),
        )
        for row in page_rows
    ]
    return ComplianceReportExportListResponse(
        items=items,
        total=len(all_rows),
        limit=limit,
        offset=offset,
    )
