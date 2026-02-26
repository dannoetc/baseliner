from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import func, select
from starlette.requests import Request

from baseliner_server.api.deps import (
    get_admin_tenant_context,
    get_scoped_session,
    require_admin_actor,
)
from baseliner_server.core.tenancy import TenantContext, TenantScopedSession
from baseliner_server.db.models import (
    AssignmentMode,
    OnboardingPlan,
    PolicyAssignment,
    Tenant,
)
from baseliner_server.schemas.onboarding_admin import (
    CreateOnboardingPlanRequest,
    OnboardingPlanAssignmentRequest,
    OnboardingPlanAssignmentResult,
    OnboardingPlanListResponse,
    OnboardingPlanResponse,
    OnboardingPlanSummary,
    UpdateOnboardingPlanRequest,
)
from baseliner_server.services.audit import emit_admin_audit

from ._common import (
    _device_ids_for_policies,
    _get_device_group_or_404,
    _get_policy_or_404,
    _invalidate_device_policies,
)

router = APIRouter(tags=["admin"])


def _parse_uuid_list(values: list[str], label: str) -> list[uuid.UUID]:
    out: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    for raw in values:
        text = str(raw or "").strip()
        if not text:
            continue
        try:
            parsed = uuid.UUID(text)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid {label}: {text}") from exc
        if parsed in seen:
            continue
        seen.add(parsed)
        out.append(parsed)
    return out


def _summary(plan: OnboardingPlan) -> OnboardingPlanSummary:
    return OnboardingPlanSummary(
        id=str(plan.id),
        tenant_id=str(plan.tenant_id),
        name=plan.name,
        description=plan.description,
        mode=plan.mode,
        rollout_strategy=plan.rollout_strategy,
        policy_ids=list(plan.policy_ids or []),
        target_group_ids=list(plan.target_group_ids or []),
        canary_group_ids=list(plan.canary_group_ids or []),
        paused=bool(plan.paused),
        created_by=plan.created_by,
        created_at=plan.created_at,
        updated_at=plan.updated_at,
    )


def _load_plan(
    db: TenantScopedSession, *, tenant_id: uuid.UUID, plan_id: uuid.UUID
) -> OnboardingPlan:
    plan = db.scalar(
        select(OnboardingPlan).where(
            OnboardingPlan.id == plan_id,
            OnboardingPlan.tenant_id == tenant_id,
        )
    )
    if plan is None:
        raise HTTPException(status_code=404, detail="Onboarding plan not found")
    return plan


def _tenant_or_404(db: TenantScopedSession, tenant_id: uuid.UUID) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


@router.get("/admin/onboarding/plans", response_model=OnboardingPlanListResponse)
def list_onboarding_plans(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> OnboardingPlanListResponse:
    total = int(
        db.scalar(
            select(func.count())
            .select_from(OnboardingPlan)
            .where(OnboardingPlan.tenant_id == tenant_ctx.id)
        )
        or 0
    )
    rows = db.scalars(
        select(OnboardingPlan)
        .where(OnboardingPlan.tenant_id == tenant_ctx.id)
        .order_by(OnboardingPlan.updated_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return OnboardingPlanListResponse(
        items=[_summary(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/admin/onboarding/plans", response_model=OnboardingPlanResponse)
def create_onboarding_plan(
    request: Request,
    payload: CreateOnboardingPlanRequest,
    actor: str = Depends(require_admin_actor),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> OnboardingPlanResponse:
    tenant_id = tenant_ctx.id
    tenant = _tenant_or_404(db, tenant_id)
    policy_ids = _parse_uuid_list(payload.policy_ids, "policy_id")
    group_ids = _parse_uuid_list(payload.target_group_ids, "target_group_id")
    canary_ids = _parse_uuid_list(payload.canary_group_ids, "canary_group_id")

    for policy_id in policy_ids:
        _get_policy_or_404(db, tenant, policy_id)
    for group_id in group_ids + canary_ids:
        _get_device_group_or_404(db, tenant, group_id)

    row = OnboardingPlan(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        description=(payload.description or "").strip() or None,
        mode=payload.mode,
        rollout_strategy=payload.rollout_strategy,
        policy_ids=[str(item) for item in policy_ids],
        target_group_ids=[str(item) for item in group_ids],
        canary_group_ids=[str(item) for item in canary_ids],
        created_by=actor,
    )
    db.add(row)
    db.flush()

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_id,
        actor_id=actor,
        action="onboarding.plan.create",
        target_type="onboarding_plan",
        target_id=str(row.id),
        data={
            "name": row.name,
            "mode": row.mode,
            "rollout_strategy": row.rollout_strategy,
            "policy_ids": row.policy_ids,
            "target_group_ids": row.target_group_ids,
            "canary_group_ids": row.canary_group_ids,
        },
    )
    db.commit()
    db.refresh(row)
    return OnboardingPlanResponse(plan=_summary(row))


@router.patch("/admin/onboarding/plans/{plan_id}", response_model=OnboardingPlanResponse)
def update_onboarding_plan(
    request: Request,
    payload: UpdateOnboardingPlanRequest,
    plan_id: str = Path(...),
    actor: str = Depends(require_admin_actor),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> OnboardingPlanResponse:
    try:
        plan_uuid = uuid.UUID(plan_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid plan_id") from exc

    row = _load_plan(db, tenant_id=tenant_ctx.id, plan_id=plan_uuid)
    tenant = _tenant_or_404(db, tenant_ctx.id)

    if payload.name is not None:
        row.name = payload.name.strip()
    if payload.description is not None:
        row.description = (payload.description or "").strip() or None
    if payload.mode is not None:
        row.mode = payload.mode
    if payload.rollout_strategy is not None:
        row.rollout_strategy = payload.rollout_strategy
    if payload.paused is not None:
        row.paused = bool(payload.paused)
    if payload.policy_ids is not None:
        policy_ids = _parse_uuid_list(payload.policy_ids, "policy_id")
        for policy_id in policy_ids:
            _get_policy_or_404(db, tenant, policy_id)
        row.policy_ids = [str(item) for item in policy_ids]
    if payload.target_group_ids is not None:
        group_ids = _parse_uuid_list(payload.target_group_ids, "target_group_id")
        for group_id in group_ids:
            _get_device_group_or_404(db, tenant, group_id)
        row.target_group_ids = [str(item) for item in group_ids]
    if payload.canary_group_ids is not None:
        canary_ids = _parse_uuid_list(payload.canary_group_ids, "canary_group_id")
        for canary_id in canary_ids:
            _get_device_group_or_404(db, tenant, canary_id)
        row.canary_group_ids = [str(item) for item in canary_ids]

    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_ctx.id,
        actor_id=actor,
        action="onboarding.plan.update",
        target_type="onboarding_plan",
        target_id=str(row.id),
        data={"mode": row.mode, "paused": row.paused},
    )
    db.commit()
    db.refresh(row)
    return OnboardingPlanResponse(plan=_summary(row))


@router.post(
    "/admin/onboarding/plans/{plan_id}/assignments",
    response_model=OnboardingPlanAssignmentResult,
)
def apply_onboarding_plan_assignments(
    request: Request,
    payload: OnboardingPlanAssignmentRequest,
    plan_id: str = Path(...),
    actor: str = Depends(require_admin_actor),
    tenant_ctx: TenantContext = Depends(get_admin_tenant_context),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> OnboardingPlanAssignmentResult:
    try:
        plan_uuid = uuid.UUID(plan_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid plan_id") from exc

    row = _load_plan(db, tenant_id=tenant_ctx.id, plan_id=plan_uuid)
    tenant = _tenant_or_404(db, tenant_ctx.id)
    if row.paused:
        raise HTTPException(status_code=409, detail="Onboarding plan is paused")

    policy_ids = _parse_uuid_list(list(row.policy_ids or []), "policy_id")
    group_ids = _parse_uuid_list(list(row.target_group_ids or []), "target_group_id")
    if not policy_ids or not group_ids:
        raise HTTPException(
            status_code=400, detail="Plan must include policy_ids and target_group_ids"
        )

    assignment_mode = payload.mode or row.mode
    mode = AssignmentMode.audit if assignment_mode == "audit" else AssignmentMode.enforce

    assigned = 0
    updated = 0
    skipped_existing = 0
    touched_policy_ids: set[uuid.UUID] = set()
    for policy_id in policy_ids:
        _get_policy_or_404(db, tenant, policy_id)
        touched_policy_ids.add(policy_id)
        for group_id in group_ids:
            _get_device_group_or_404(db, tenant, group_id)
            existing = db.scalar(
                select(PolicyAssignment).where(
                    PolicyAssignment.tenant_id == tenant_ctx.id,
                    PolicyAssignment.policy_id == policy_id,
                    PolicyAssignment.group_id == group_id,
                )
            )
            if existing is None:
                db.add(
                    PolicyAssignment(
                        tenant_id=tenant_ctx.id,
                        policy_id=policy_id,
                        group_id=group_id,
                        mode=mode,
                        priority=payload.priority,
                        active=True,
                    )
                )
                assigned += 1
                continue

            changed = False
            if existing.mode != mode:
                existing.mode = mode
                changed = True
            if int(existing.priority or 0) != int(payload.priority):
                existing.priority = payload.priority
                changed = True
            if not bool(existing.active):
                existing.active = True
                changed = True
            if changed:
                updated += 1
            else:
                skipped_existing += 1

    db.flush()
    affected_device_ids = _device_ids_for_policies(
        db, tenant_id=tenant_ctx.id, policy_ids=list(touched_policy_ids)
    )
    _invalidate_device_policies(db, affected_device_ids)
    emit_admin_audit(
        db,
        request,
        tenant_id=tenant_ctx.id,
        actor_id=actor,
        action="onboarding.plan.assignments.apply",
        target_type="onboarding_plan",
        target_id=str(row.id),
        data={
            "mode": mode.value,
            "priority": payload.priority,
            "assigned": assigned,
            "updated": updated,
            "skipped_existing": skipped_existing,
            "affected_devices": len(affected_device_ids),
        },
    )
    db.commit()
    return OnboardingPlanAssignmentResult(
        plan_id=str(row.id),
        tenant_id=str(row.tenant_id),
        assignment_mode=mode.value,
        priority=payload.priority,
        assigned=assigned,
        updated=updated,
        skipped_existing=skipped_existing,
        targets={
            "policy_ids": [str(item) for item in policy_ids],
            "target_group_ids": [str(item) for item in group_ids],
        },
    )
