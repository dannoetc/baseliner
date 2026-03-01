from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy import desc, select

from baseliner_server.api.deps import (
    AdminKey,
    get_admin_tenant_context,
    get_scoped_session,
    require_admin,
    require_admin_actor,
    require_admin_scope,
)
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.db.models import (
    AdminScope,
    AutomationSchedule,
    AutomationWindow,
    RemediationPlaybook,
    RemediationPlaybookRun,
    RemediationPlaybookStep,
)
from baseliner_server.schemas.remediation import (
    AutomationScheduleCreate,
    AutomationScheduleOut,
    AutomationSchedulePatch,
    AutomationWindowCreate,
    AutomationWindowOut,
    AutomationWindowPatch,
    RemediationPlaybookCreate,
    RemediationPlaybookOut,
    RemediationPlaybookPatch,
    RemediationPlaybookRunOut,
    RemediationPlaybookStepOut,
)
from baseliner_server.services.audit import emit_admin_audit
from baseliner_server.services.remediation_actions import (
    actions_for_playbook,
    extract_legacy_fix_params,
    merge_legacy_payload,
    step_order_for_playbook,
)

router = APIRouter(tags=["admin"])


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_step_out(row: RemediationPlaybookStep) -> RemediationPlaybookStepOut:
    return RemediationPlaybookStepOut(
        id=str(row.id),
        step_ordinal=int(row.step_ordinal),
        step_type=row.step_type,
        status=row.status,
        command_id=str(row.command_id) if row.command_id else None,
        run_id=str(row.run_id) if row.run_id else None,
        started_at=row.started_at,
        ended_at=row.ended_at,
        result_json=row.result_json or {},
        error_json=row.error_json or {},
    )


def _as_run_out(db: TenantScopedSession, row: RemediationPlaybookRun) -> RemediationPlaybookRunOut:
    steps = list(
        db.scalars(
            select(RemediationPlaybookStep)
            .where(RemediationPlaybookStep.playbook_run_id == row.id)
            .order_by(RemediationPlaybookStep.step_ordinal.asc())
        )
    )
    return RemediationPlaybookRunOut(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        remediation_id=str(row.playbook_id) if row.playbook_id else None,
        playbook_id=str(row.playbook_id) if row.playbook_id else None,
        device_id=str(row.device_id),
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        trigger_run_id=str(row.trigger_run_id) if row.trigger_run_id else None,
        trigger_reason=row.trigger_reason,
        status=row.status,
        started_at=row.started_at,
        ended_at=row.ended_at,
        evidence_run_id=str(row.evidence_run_id) if row.evidence_run_id else None,
        diagnostic_command_id=str(row.diagnostic_command_id) if row.diagnostic_command_id else None,
        diagnostic_meta_json=row.diagnostic_meta_json or {},
        terminal_reason=row.terminal_reason,
        human_action_required=bool(row.human_action_required),
        human_action_hint=row.human_action_hint,
        last_error=row.last_error,
        last_transition_at=row.last_transition_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        steps=[_as_step_out(step) for step in steps],
    )


@router.get(
    "/admin/automation/windows",
    response_model=list[AutomationWindowOut],
    dependencies=[Depends(require_admin)],
)
def list_automation_windows(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> list[AutomationWindowOut]:
    rows = list(
        db.scalars(
            select(AutomationWindow)
            .where(AutomationWindow.tenant_id == tenant.id)
            .order_by(desc(AutomationWindow.created_at))
        )
    )
    return [
        AutomationWindowOut(
            id=str(row.id),
            tenant_id=str(row.tenant_id),
            scope_type=row.scope_type,
            scope_id=row.scope_id,
            mode=row.mode,
            starts_at=row.starts_at,
            ends_at=row.ends_at,
            reason=row.reason,
            is_active=bool(row.is_active),
            created_by=row.created_by,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.post("/admin/automation/windows", response_model=AutomationWindowOut)
def create_automation_window(
    request: Request,
    payload: AutomationWindowCreate,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AutomationWindowOut:
    row = AutomationWindow(
        tenant_id=tenant.id,
        scope_type=payload.scope_type,
        scope_id=payload.scope_id,
        mode=payload.mode,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        reason=payload.reason,
        created_by=admin_actor,
        is_active=payload.is_active,
    )
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="automation_window.create",
        target_type="automation_window",
        target_id=str(row.id),
        data=payload.model_dump(),
    )
    db.commit()
    db.refresh(row)
    return AutomationWindowOut(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        scope_type=row.scope_type,
        scope_id=row.scope_id,
        mode=row.mode,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
        reason=row.reason,
        is_active=bool(row.is_active),
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.patch("/admin/automation/windows/{window_id}", response_model=AutomationWindowOut)
def update_automation_window(
    request: Request,
    payload: AutomationWindowPatch,
    window_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AutomationWindowOut:
    row = db.scalar(
        select(AutomationWindow).where(
            AutomationWindow.id == window_id, AutomationWindow.tenant_id == tenant.id
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Automation window not found")
    patch = payload.model_dump(exclude_none=True)
    for key, value in patch.items():
        setattr(row, key, value)
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="automation_window.update",
        target_type="automation_window",
        target_id=str(row.id),
        data=patch,
    )
    db.commit()
    db.refresh(row)
    return AutomationWindowOut(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        scope_type=row.scope_type,
        scope_id=row.scope_id,
        mode=row.mode,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
        reason=row.reason,
        is_active=bool(row.is_active),
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.delete("/admin/automation/windows/{window_id}")
def delete_automation_window(
    request: Request,
    window_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> dict[str, bool]:
    row = db.scalar(
        select(AutomationWindow).where(
            AutomationWindow.id == window_id, AutomationWindow.tenant_id == tenant.id
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Automation window not found")
    db.delete(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="automation_window.delete",
        target_type="automation_window",
        target_id=str(window_id),
        data={},
    )
    db.commit()
    return {"ok": True}


@router.get(
    "/admin/automation/schedules",
    response_model=list[AutomationScheduleOut],
    dependencies=[Depends(require_admin)],
)
def list_automation_schedules(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> list[AutomationScheduleOut]:
    rows = list(
        db.scalars(
            select(AutomationSchedule)
            .where(AutomationSchedule.tenant_id == tenant.id)
            .order_by(desc(AutomationSchedule.created_at))
        )
    )
    return [
        AutomationScheduleOut(
            id=str(row.id),
            tenant_id=str(row.tenant_id),
            name=row.name,
            action_type=row.action_type,
            scope_type=row.scope_type,
            scope_id=row.scope_id,
            interval_seconds=int(row.interval_seconds),
            timezone=row.timezone,
            jitter_seconds=int(row.jitter_seconds),
            enabled=bool(row.enabled),
            payload_json=row.payload_json or {},
            next_run_at=row.next_run_at,
            last_run_at=row.last_run_at,
            created_by=row.created_by,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.post("/admin/automation/schedules", response_model=AutomationScheduleOut)
def create_automation_schedule(
    request: Request,
    payload: AutomationScheduleCreate,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AutomationScheduleOut:
    row = AutomationSchedule(
        tenant_id=tenant.id,
        name=payload.name,
        action_type=payload.action_type,
        scope_type=payload.scope_type,
        scope_id=payload.scope_id,
        interval_seconds=payload.interval_seconds,
        timezone=payload.timezone,
        jitter_seconds=payload.jitter_seconds,
        enabled=payload.enabled,
        payload_json=payload.payload_json,
        next_run_at=_now(),
        created_by=admin_actor,
    )
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="automation_schedule.create",
        target_type="automation_schedule",
        target_id=str(row.id),
        data=payload.model_dump(),
    )
    db.commit()
    db.refresh(row)
    return AutomationScheduleOut(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        name=row.name,
        action_type=row.action_type,
        scope_type=row.scope_type,
        scope_id=row.scope_id,
        interval_seconds=int(row.interval_seconds),
        timezone=row.timezone,
        jitter_seconds=int(row.jitter_seconds),
        enabled=bool(row.enabled),
        payload_json=row.payload_json or {},
        next_run_at=row.next_run_at,
        last_run_at=row.last_run_at,
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.patch("/admin/automation/schedules/{schedule_id}", response_model=AutomationScheduleOut)
def update_automation_schedule(
    request: Request,
    payload: AutomationSchedulePatch,
    schedule_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> AutomationScheduleOut:
    row = db.scalar(
        select(AutomationSchedule).where(
            AutomationSchedule.id == schedule_id, AutomationSchedule.tenant_id == tenant.id
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Automation schedule not found")
    patch = payload.model_dump(exclude_none=True)
    for key, value in patch.items():
        setattr(row, key, value)
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="automation_schedule.update",
        target_type="automation_schedule",
        target_id=str(row.id),
        data=patch,
    )
    db.commit()
    db.refresh(row)
    return AutomationScheduleOut(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        name=row.name,
        action_type=row.action_type,
        scope_type=row.scope_type,
        scope_id=row.scope_id,
        interval_seconds=int(row.interval_seconds),
        timezone=row.timezone,
        jitter_seconds=int(row.jitter_seconds),
        enabled=bool(row.enabled),
        payload_json=row.payload_json or {},
        next_run_at=row.next_run_at,
        last_run_at=row.last_run_at,
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.delete("/admin/automation/schedules/{schedule_id}")
def delete_automation_schedule(
    request: Request,
    schedule_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> dict[str, bool]:
    row = db.scalar(
        select(AutomationSchedule).where(
            AutomationSchedule.id == schedule_id, AutomationSchedule.tenant_id == tenant.id
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Automation schedule not found")
    db.delete(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="automation_schedule.delete",
        target_type="automation_schedule",
        target_id=str(schedule_id),
        data={},
    )
    db.commit()
    return {"ok": True}


@router.get(
    "/admin/remediation/playbooks",
    response_model=list[RemediationPlaybookOut],
    dependencies=[Depends(require_admin)],
)
def list_playbooks(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> list[RemediationPlaybookOut]:
    rows = list(
        db.scalars(
            select(RemediationPlaybook)
            .where(RemediationPlaybook.tenant_id == tenant.id)
            .order_by(desc(RemediationPlaybook.created_at))
        )
    )
    return [
        # `fix_script_id`/`fix_params_json` remain for one-release compatibility.
        RemediationPlaybookOut(
            id=str(row.id),
            tenant_id=str(row.tenant_id),
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            actions=actions_for_playbook(row),
            fix_script_id=str(row.fix_script_id) if row.fix_script_id else None,
            fix_params_json=extract_legacy_fix_params(row.fix_params_json),
            enabled=bool(row.enabled),
            created_by=row.created_by,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.post("/admin/remediation/playbooks", response_model=RemediationPlaybookOut)
def create_playbook(
    request: Request,
    payload: RemediationPlaybookCreate,
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationPlaybookOut:
    row = RemediationPlaybook(
        tenant_id=tenant.id,
        resource_type=payload.resource_type.strip().lower(),
        resource_id=payload.resource_id.strip().lower(),
        fix_script_id=None,
        fix_params_json={},
        enabled=payload.enabled,
        created_by=admin_actor,
    )
    merge_legacy_payload(
        playbook=row,
        actions=[action.model_dump(exclude_none=True) for action in payload.actions],
        fix_script_id=payload.fix_script_id,
        fix_params_json=payload.fix_params_json,
    )
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_playbook.create",
        target_type="remediation_playbook",
        target_id=str(row.id),
        data=payload.model_dump(),
    )
    db.commit()
    db.refresh(row)
    return RemediationPlaybookOut(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        actions=actions_for_playbook(row),
        fix_script_id=str(row.fix_script_id) if row.fix_script_id else None,
        fix_params_json=extract_legacy_fix_params(row.fix_params_json),
        enabled=bool(row.enabled),
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.patch("/admin/remediation/playbooks/{playbook_id}", response_model=RemediationPlaybookOut)
def update_playbook(
    request: Request,
    payload: RemediationPlaybookPatch,
    playbook_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationPlaybookOut:
    row = db.scalar(
        select(RemediationPlaybook).where(
            RemediationPlaybook.id == playbook_id, RemediationPlaybook.tenant_id == tenant.id
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Remediation playbook not found")
    patch = payload.model_dump(exclude_none=True)
    if "actions" in patch or "fix_script_id" in patch or "fix_params_json" in patch:
        merge_legacy_payload(
            playbook=row,
            actions=patch.get("actions"),
            fix_script_id=patch.get("fix_script_id"),
            fix_params_json=patch.get("fix_params_json"),
        )
        patch.pop("actions", None)
        patch.pop("fix_script_id", None)
        patch.pop("fix_params_json", None)
    for key, value in patch.items():
        setattr(row, key, value)
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_playbook.update",
        target_type="remediation_playbook",
        target_id=str(row.id),
        data=payload.model_dump(exclude_none=True),
    )
    db.commit()
    db.refresh(row)
    return RemediationPlaybookOut(
        id=str(row.id),
        tenant_id=str(row.tenant_id),
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        actions=actions_for_playbook(row),
        fix_script_id=str(row.fix_script_id) if row.fix_script_id else None,
        fix_params_json=extract_legacy_fix_params(row.fix_params_json),
        enabled=bool(row.enabled),
        created_by=row.created_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.delete("/admin/remediation/playbooks/{playbook_id}")
def delete_playbook(
    request: Request,
    playbook_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> dict[str, bool]:
    row = db.scalar(
        select(RemediationPlaybook).where(
            RemediationPlaybook.id == playbook_id, RemediationPlaybook.tenant_id == tenant.id
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Remediation playbook not found")
    db.delete(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_playbook.delete",
        target_type="remediation_playbook",
        target_id=str(playbook_id),
        data={},
    )
    db.commit()
    return {"ok": True}


@router.get(
    "/admin/remediation/playbooks/runs",
    response_model=list[RemediationPlaybookRunOut],
    dependencies=[Depends(require_admin)],
)
def list_playbook_runs(
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
    device_id: uuid.UUID | None = Query(None),
    resource_type: str | None = Query(None),
    resource_id: str | None = Query(None),
    status: str | None = Query(None),
    trigger_run_id: uuid.UUID | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> list[RemediationPlaybookRunOut]:
    stmt = select(RemediationPlaybookRun).where(RemediationPlaybookRun.tenant_id == tenant.id)
    if device_id:
        stmt = stmt.where(RemediationPlaybookRun.device_id == device_id)
    if resource_type:
        stmt = stmt.where(RemediationPlaybookRun.resource_type == resource_type.strip().lower())
    if resource_id:
        stmt = stmt.where(RemediationPlaybookRun.resource_id == resource_id.strip().lower())
    if status:
        stmt = stmt.where(RemediationPlaybookRun.status == status.strip().lower())
    if trigger_run_id:
        stmt = stmt.where(RemediationPlaybookRun.trigger_run_id == trigger_run_id)
    rows = list(
        db.scalars(
            stmt.order_by(desc(RemediationPlaybookRun.created_at)).offset(offset).limit(limit)
        )
    )
    return [_as_run_out(db, row) for row in rows]


@router.get(
    "/admin/remediation/playbooks/runs/{playbook_run_id}",
    response_model=RemediationPlaybookRunOut,
    dependencies=[Depends(require_admin)],
)
def get_playbook_run(
    playbook_run_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationPlaybookRunOut:
    row = db.scalar(
        select(RemediationPlaybookRun).where(
            RemediationPlaybookRun.id == playbook_run_id,
            RemediationPlaybookRun.tenant_id == tenant.id,
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Playbook run not found")
    return _as_run_out(db, row)


@router.post(
    "/admin/remediation/playbooks/runs/{playbook_run_id}/resume",
    response_model=RemediationPlaybookRunOut,
)
def resume_playbook_run(
    request: Request,
    playbook_run_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationPlaybookRunOut:
    row = db.scalar(
        select(RemediationPlaybookRun).where(
            RemediationPlaybookRun.id == playbook_run_id,
            RemediationPlaybookRun.tenant_id == tenant.id,
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Playbook run not found")
    row.status = "queued"
    row.last_error = None
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_playbook_run.resume",
        target_type="remediation_playbook_run",
        target_id=str(playbook_run_id),
        data={},
    )
    db.commit()
    db.refresh(row)
    return _as_run_out(db, row)


@router.post(
    "/admin/remediation/playbooks/runs/{playbook_run_id}/cancel",
    response_model=RemediationPlaybookRunOut,
)
def cancel_playbook_run(
    request: Request,
    playbook_run_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationPlaybookRunOut:
    row = db.scalar(
        select(RemediationPlaybookRun).where(
            RemediationPlaybookRun.id == playbook_run_id,
            RemediationPlaybookRun.tenant_id == tenant.id,
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail="Playbook run not found")
    row.status = "canceled"
    row.ended_at = _now()
    db.add(row)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_playbook_run.cancel",
        target_type="remediation_playbook_run",
        target_id=str(playbook_run_id),
        data={},
    )
    db.commit()
    db.refresh(row)
    return _as_run_out(db, row)


@router.post(
    "/admin/remediation/playbooks/runs/{playbook_run_id}/retry",
    response_model=RemediationPlaybookRunOut,
)
def retry_playbook_run(
    request: Request,
    playbook_run_id: uuid.UUID = Path(...),
    tenant: TenantContext = Depends(get_admin_tenant_context),
    _admin_key: AdminKey = Depends(require_admin_scope(AdminScope.tenant_admin)),
    admin_actor: str = Depends(require_admin_actor),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> RemediationPlaybookRunOut:
    original = db.scalar(
        select(RemediationPlaybookRun).where(
            RemediationPlaybookRun.id == playbook_run_id,
            RemediationPlaybookRun.tenant_id == tenant.id,
        )
    )
    if not original:
        raise HTTPException(status_code=404, detail="Playbook run not found")
    clone = RemediationPlaybookRun(
        tenant_id=original.tenant_id,
        playbook_id=original.playbook_id,
        device_id=original.device_id,
        resource_type=original.resource_type,
        resource_id=original.resource_id,
        trigger_run_id=original.trigger_run_id,
        trigger_reason="manual_retry",
        status="queued",
        terminal_reason=None,
        human_action_required=False,
        human_action_hint=None,
        last_transition_at=_now(),
    )
    db.add(clone)
    db.flush()
    playbook = db.get(RemediationPlaybook, clone.playbook_id) if clone.playbook_id else None
    step_order = (
        step_order_for_playbook(playbook)
        if playbook
        else [
            "retry_run",
            "run_fix_script",
            "retry_run_validate",
            "collect_diagnostics",
            "emit_webhook",
        ]
    )
    for idx, step_type in enumerate(step_order, start=1):
        db.add(
            RemediationPlaybookStep(
                playbook_run_id=clone.id,
                step_ordinal=idx,
                step_type=step_type,
                status="pending",
            )
        )
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant.id,
        actor_id=admin_actor,
        action="remediation_playbook_run.retry",
        target_type="remediation_playbook_run",
        target_id=str(playbook_run_id),
        data={"new_playbook_run_id": str(clone.id)},
    )
    db.commit()
    db.refresh(clone)
    return _as_run_out(db, clone)
