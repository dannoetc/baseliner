from __future__ import annotations

import io
import json
import uuid
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.db.models import (
    ComplianceException,
    ComplianceExceptionStatus,
    Device,
    DeviceGroupMembership,
    Policy,
    PolicyResourceControl,
    Run,
    RunItem,
)
from baseliner_server.schemas.compliance import (
    ComplianceSnapshotResponse,
    ComplianceSnapshotTotals,
    ControlSummaryItem,
    DeviceControlItem,
    DeviceSummaryItem,
)
from baseliner_server.services.compliance_controls import lookup_controls_from_mappings
from baseliner_server.services.evidence import build_evidence_payload, render_evidence_text


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resource_status_from_run_item(item: RunItem) -> str:
    if item.compliant_after is True:
        return "compliant"
    if item.compliant_after is False:
        return "noncompliant"
    return "unknown"


_CLOSURE_STAGES = ("detected", "policy_mapped", "targeted", "enforced", "validated", "evidenced")
_CLOSURE_RANK = {stage: idx for idx, stage in enumerate(_CLOSURE_STAGES)}


@dataclass
class ResourceEval:
    status: str
    evidence_at: datetime | None
    evidence_id: str | None


@dataclass
class DeviceControlEval:
    status: str
    last_evidence_at: datetime | None
    evidence_id: str | None
    observed_any: bool


def _resolve_closure_stage(
    *,
    mapped_resource_count: int,
    observed_any: bool,
    status: str,
    evidence_id: str | None,
) -> tuple[str, list[str]]:
    blockers: list[str] = []
    if mapped_resource_count <= 0:
        blockers.append("map control to policy resources")
        return "detected", blockers
    if not observed_any:
        blockers.append("run enforcement on targeted devices")
        return "targeted", blockers
    if status == "unknown":
        blockers.append("collect validation result")
        return "enforced", blockers
    if not evidence_id:
        blockers.append("capture evidence for latest validation")
        return "validated", blockers
    return "evidenced", blockers


def _build_device_filter_stmt(
    *,
    tenant_id: uuid.UUID,
    device_ids: list[uuid.UUID] | None = None,
    device_group_id: uuid.UUID | None = None,
) -> Select[tuple[Device]]:
    stmt = select(Device).where(Device.tenant_id == tenant_id)
    if device_ids:
        stmt = stmt.where(Device.id.in_(device_ids))
    if device_group_id:
        stmt = stmt.join(
            DeviceGroupMembership,
            and_(
                DeviceGroupMembership.device_id == Device.id,
                DeviceGroupMembership.tenant_id == tenant_id,
                DeviceGroupMembership.group_id == device_group_id,
                DeviceGroupMembership.matched.is_(True),
            ),
        )
    return stmt.order_by(Device.id.asc())


def compute_compliance_snapshot(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    as_of: datetime | None,
    framework: str | None = None,
    severity: str | None = None,
    include_exceptions: bool = True,
    device_ids: list[uuid.UUID] | None = None,
    device_group_id: uuid.UUID | None = None,
    level: str = "both",
    page: int = 1,
    per_page: int = 50,
) -> ComplianceSnapshotResponse:
    as_of_value = _as_aware(as_of or _utcnow())
    policy = db.scalar(
        select(Policy).where(
            Policy.id == baseline_pack_id,
            Policy.tenant_id == tenant_id,
        )
    )
    if policy is None:
        raise ValueError("baseline pack not found")

    mapped_rows = list(
        db.execute(
            select(
                PolicyResourceControl.resource_type,
                PolicyResourceControl.resource_id,
            ).where(
                PolicyResourceControl.tenant_id == tenant_id,
                PolicyResourceControl.policy_id == baseline_pack_id,
            )
        ).all()
    )
    control_resources: dict[tuple[str, str], list[tuple[str, str]]] = {}
    control_meta: dict[tuple[str, str], dict[str, Any]] = {}
    for resource_type, resource_id in mapped_rows:
        controls = lookup_controls_from_mappings(
            db,
            tenant_id=tenant_id,
            policy_id=baseline_pack_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        for c in controls:
            if framework and c.get("framework") != framework:
                continue
            if severity and str(c.get("severity") or "").lower() != severity.lower():
                continue
            key = (str(c["framework"]), str(c["control_id"]))
            control_meta[key] = c
            control_resources.setdefault(key, []).append((str(resource_type), str(resource_id)))

    devices = list(
        db.scalars(
            _build_device_filter_stmt(
                tenant_id=tenant_id, device_ids=device_ids, device_group_id=device_group_id
            )
        ).all()
    )
    if not devices or not control_resources:
        return ComplianceSnapshotResponse(
            baseline_pack_id=str(baseline_pack_id),
            baseline_pack_version=policy.schema_version,
            as_of=as_of_value,
            control_summary=[],
            device_summary=[],
            totals=ComplianceSnapshotTotals(devices_scanned=len(devices), controls_scanned=0),
        )

    target_keys = {k for resources in control_resources.values() for k in resources}
    type_set = {k[0] for k in target_keys}
    id_set = {k[1] for k in target_keys}
    device_id_set = {d.id for d in devices}

    run_rows = list(
        db.execute(
            select(RunItem, Run.device_id, Run.started_at)
            .join(Run, Run.id == RunItem.run_id)
            .where(
                RunItem.tenant_id == tenant_id,
                Run.tenant_id == tenant_id,
                Run.device_id.in_(device_id_set),
                Run.started_at <= as_of_value,
                RunItem.resource_type.in_(type_set),
                RunItem.resource_id.in_(id_set),
            )
            .order_by(Run.device_id.asc(), Run.started_at.desc(), RunItem.ordinal.desc())
        ).all()
    )

    # (device_id, resource_type, resource_id) -> latest eval
    latest_by_device_resource: dict[tuple[uuid.UUID, str, str], ResourceEval] = {}
    for item, run_device_id, run_started_at in run_rows:
        resource_key = (run_device_id, item.resource_type, item.resource_id)
        if resource_key in latest_by_device_resource:
            continue
        latest_by_device_resource[resource_key] = ResourceEval(
            status=_resource_status_from_run_item(item),
            evidence_at=_as_aware(run_started_at) if run_started_at else None,
            evidence_id=str(item.id),
        )

    approved_exceptions = list(
        db.scalars(
            select(ComplianceException).where(
                ComplianceException.tenant_id == tenant_id,
                ComplianceException.baseline_pack_id == baseline_pack_id,
                ComplianceException.status == ComplianceExceptionStatus.approved,
                or_(
                    ComplianceException.expires_at.is_(None),
                    ComplianceException.expires_at > as_of_value,
                ),
            )
        ).all()
    )
    exceptions_by_control: dict[tuple[str, str], list[ComplianceException]] = defaultdict(list)
    for exc in approved_exceptions:
        exceptions_by_control[(exc.framework, exc.control_id)].append(exc)

    device_control_evals: dict[tuple[uuid.UUID, str, str], DeviceControlEval] = {}
    for device in devices:
        for ckey, resources in control_resources.items():
            framework_value, control_id_value = ckey
            last_evidence_at: datetime | None = None
            evidence_id: str | None = None
            has_noncompliant = False
            all_compliant = True
            observed_any = False
            for rtype, rid in resources:
                resource_eval = latest_by_device_resource.get((device.id, rtype, rid))
                if resource_eval is None:
                    all_compliant = False
                    continue
                observed_any = True
                if resource_eval.status == "noncompliant":
                    has_noncompliant = True
                if resource_eval.status != "compliant":
                    all_compliant = False
                if resource_eval.evidence_at and (
                    last_evidence_at is None or resource_eval.evidence_at > last_evidence_at
                ):
                    last_evidence_at = resource_eval.evidence_at
                    evidence_id = resource_eval.evidence_id

            status = "unknown"
            if has_noncompliant:
                status = "noncompliant"
            elif observed_any and all_compliant:
                status = "compliant"

            if include_exceptions:
                for exc in exceptions_by_control.get(ckey, []):
                    if exc.all_devices or exc.device_id == device.id:
                        status = "waived"
                        break

            device_control_evals[(device.id, framework_value, control_id_value)] = (
                DeviceControlEval(
                    status=status,
                    last_evidence_at=last_evidence_at,
                    evidence_id=evidence_id,
                    observed_any=observed_any,
                )
            )

    control_summary: list[ControlSummaryItem] = []
    for ckey, meta in sorted(control_meta.items()):
        framework_value, control_id_value = ckey
        statuses = [
            device_control_evals[(d.id, framework_value, control_id_value)]
            for d in devices
            if (d.id, framework_value, control_id_value) in device_control_evals
        ]
        closure_counts = {stage: 0 for stage in _CLOSURE_STAGES}
        per_device_stages: list[str] = []
        mapped_resource_count = len(control_resources.get(ckey, []))
        for eval_status in statuses:
            closure_stage, _ = _resolve_closure_stage(
                mapped_resource_count=mapped_resource_count,
                observed_any=eval_status.observed_any,
                status=eval_status.status,
                evidence_id=eval_status.evidence_id,
            )
            closure_counts[closure_stage] += 1
            per_device_stages.append(closure_stage)
        control_closure_stage = (
            min(per_device_stages, key=lambda stage: _CLOSURE_RANK.get(stage, 0))
            if per_device_stages
            else ("policy_mapped" if mapped_resource_count > 0 else "detected")
        )
        control_summary.append(
            ControlSummaryItem(
                framework=framework_value,
                control_id=control_id_value,
                title=str(meta.get("title") or control_id_value),
                severity=str(meta.get("severity") or "medium"),
                total_devices=len(devices),
                compliant=sum(1 for s in statuses if s.status == "compliant"),
                noncompliant=sum(1 for s in statuses if s.status == "noncompliant"),
                unknown=sum(1 for s in statuses if s.status == "unknown"),
                exceptions=sum(1 for s in statuses if s.status == "waived"),
                last_evidence_at=max(
                    (s.last_evidence_at for s in statuses if s.last_evidence_at), default=None
                ),
                closure_stage=control_closure_stage,  # type: ignore[arg-type]
                closure_counts=closure_counts,
            )
        )

    device_summary: list[DeviceSummaryItem] = []
    if level in {"device", "both"}:
        start = max(0, (page - 1) * per_page)
        end = start + per_page
        for device in devices[start:end]:
            controls = []
            for ckey, meta in sorted(control_meta.items()):
                eval_row: DeviceControlEval | None = device_control_evals.get(
                    (device.id, ckey[0], ckey[1])
                )
                if eval_row is None:
                    continue
                mapped_resource_count = len(control_resources.get(ckey, []))
                closure_stage, closure_blockers = _resolve_closure_stage(
                    mapped_resource_count=mapped_resource_count,
                    observed_any=eval_row.observed_any,
                    status=eval_row.status,
                    evidence_id=eval_row.evidence_id,
                )
                controls.append(
                    DeviceControlItem(
                        framework=ckey[0],
                        control_id=ckey[1],
                        status=eval_row.status,  # type: ignore[arg-type]
                        last_evidence_at=eval_row.last_evidence_at,
                        evidence_id=eval_row.evidence_id,
                        title=str(meta.get("title") or ckey[1]),
                        severity=str(meta.get("severity") or "medium"),
                        closure_stage=closure_stage,  # type: ignore[arg-type]
                        closure_blockers=closure_blockers,
                    )
                )
            device_summary.append(DeviceSummaryItem(device_id=str(device.id), controls=controls))

    if level == "control":
        device_summary = []
    if level == "device":
        control_summary = []

    return ComplianceSnapshotResponse(
        baseline_pack_id=str(baseline_pack_id),
        baseline_pack_version=policy.schema_version,
        as_of=as_of_value,
        control_summary=control_summary,
        device_summary=device_summary,
        totals=ComplianceSnapshotTotals(
            devices_scanned=len(devices),
            controls_scanned=len(control_meta),
        ),
    )


def build_monthly_audit_pack(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    baseline_pack_id: uuid.UUID,
    month_start: datetime,
    include_exceptions: bool,
) -> bytes:
    month_start_aware = _as_aware(month_start).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    if month_start_aware.month == 12:
        month_end = month_start_aware.replace(year=month_start_aware.year + 1, month=1)
    else:
        month_end = month_start_aware.replace(month=month_start_aware.month + 1)

    runs = list(
        db.scalars(
            select(Run)
            .where(
                Run.tenant_id == tenant_id,
                Run.started_at >= month_start_aware,
                Run.started_at < month_end,
            )
            .order_by(Run.started_at.asc())
        ).all()
    )
    filtered_runs = []
    for run in runs:
        snap = run.policy_snapshot or {}
        if str(snap.get("policy_id") or "") == str(baseline_pack_id):
            filtered_runs.append(run)

    evidence_rows: list[dict[str, Any]] = []
    txt_by_device: dict[str, list[str]] = defaultdict(list)
    for run in filtered_runs:
        payload = build_evidence_payload(db, run_id=str(run.id), base_url=None)
        txt = render_evidence_text(payload)
        device_id = str((payload.get("device") or {}).get("id") or "unknown")
        txt_by_device[device_id].append(txt)
        for item in payload.get("items") or []:
            evidence_rows.append(
                {
                    "run_item_id": f"{run.id}:{item.get('ordinal')}",
                    "device_id": device_id,
                    "resource_id": item.get("resource_id"),
                    "timestamp": payload.get("run", {}).get("started_at"),
                    "result": (
                        "compliant"
                        if item.get("compliant_after") is True
                        else "noncompliant"
                        if item.get("compliant_after") is False
                        else "unknown"
                    ),
                    "details": (item.get("error") or {}).get("message") or "",
                    "controls": item.get("controls") or [],
                }
            )

    exceptions_payload: list[dict[str, Any]] = []
    if include_exceptions:
        exceptions = list(
            db.scalars(
                select(ComplianceException).where(
                    ComplianceException.tenant_id == tenant_id,
                    ComplianceException.baseline_pack_id == baseline_pack_id,
                )
            ).all()
        )
        for exc in exceptions:
            exceptions_payload.append(
                {
                    "exception_id": str(exc.id),
                    "framework": exc.framework,
                    "control_id": exc.control_id,
                    "status": getattr(exc.status, "value", str(exc.status)),
                    "device_id": str(exc.device_id) if exc.device_id else None,
                    "all_devices": exc.all_devices,
                    "reason": exc.reason,
                    "created_by": exc.created_by,
                    "approved_by": exc.approved_by,
                    "created_at": exc.created_at.isoformat() if exc.created_at else None,
                    "approved_at": exc.approved_at.isoformat() if exc.approved_at else None,
                    "expires_at": exc.expires_at.isoformat() if exc.expires_at else None,
                    "revoked_at": exc.revoked_at.isoformat() if exc.revoked_at else None,
                }
            )

    evidence_json = {
        "schema_version": 2,
        "tenant_id": str(tenant_id),
        "baseline_pack_id": str(baseline_pack_id),
        "exported_at": _utcnow().isoformat(),
        "evidence": evidence_rows,
    }
    manifest = {
        "schema_version": 1,
        "artifacts": [
            "evidence.json",
            "exceptions.json",
            "device-summaries/*.txt",
        ],
    }

    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("evidence.json", json.dumps(evidence_json, indent=2))
        zf.writestr("exceptions.json", json.dumps(exceptions_payload, indent=2))
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        for device_id, summaries in txt_by_device.items():
            zf.writestr(f"device-summaries/{device_id}.txt", "\n\n".join(summaries))
    return bundle.getvalue()


def write_export_bundle(*, export_id: uuid.UUID, payload: bytes) -> str:
    out_dir = Path(settings.report_export_filesystem_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{export_id}.zip"
    path.write_bytes(payload)
    return str(path)
