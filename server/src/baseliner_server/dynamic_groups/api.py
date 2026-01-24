from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy import select

from baseliner_server.api.deps import get_scoped_session, require_admin
from baseliner_server.core.tenancy import TenantScopedSession
from baseliner_server.db.models import (
    DeviceGroup,
    DeviceGroupMembership,
    DeviceGroupMembershipMode,
)

from .compiler import extract_field_paths, flatten_fields
from .models import Rule
from .services import (
    evaluate_device_event,
    preview_group,
    recompute_group,
    refresh_group_field_index,
)

router = APIRouter(prefix="/groups", tags=["dynamic-groups"], dependencies=[Depends(require_admin)])

RULE_ADAPTER = TypeAdapter(Rule)


class DynamicGroupCreateRequest(BaseModel):
    name: str
    description: str | None = None
    expression_ast: Rule
    owner: str | None = None
    priority: int = 0
    active: bool = True


class DynamicGroupUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    expression_ast: Rule | None = None
    owner: str | None = None
    priority: int | None = None
    active: bool | None = None


class DynamicGroupOut(BaseModel):
    id: str
    name: str
    description: str | None = None
    expression_ast: dict[str, Any]
    owner: str | None = None
    priority: int
    active: bool
    version: int
    created_at: datetime
    updated_at: datetime
    field_paths: list[str] = Field(default_factory=list)


class MembershipOut(BaseModel):
    group_id: str
    device_id: str
    matched: bool
    matched_at: datetime | None = None
    reason: dict[str, Any] | None = None
    version: int


class MembershipListResponse(BaseModel):
    items: list[MembershipOut]
    limit: int
    offset: int


class PreviewRequest(BaseModel):
    expression_ast: Rule
    limit: int = 10


class PreviewResponse(BaseModel):
    count: int
    device_ids: list[str]


class DeviceEventRequest(BaseModel):
    changed_fields: list[str] = Field(default_factory=list)


def _get_group_or_404(db: TenantScopedSession, group_id: str) -> DeviceGroup:
    group = db.db.get(DeviceGroup, group_id)
    if (
        group is None
        or str(group.tenant_id) != str(db.tenant.id)
        or group.membership_mode != DeviceGroupMembershipMode.dynamic
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dynamic group not found")
    return group


def _group_to_out(group: DeviceGroup) -> DynamicGroupOut:
    rule = RULE_ADAPTER.validate_python(group.expression_ast or {})
    field_paths = flatten_fields(extract_field_paths(rule))
    return DynamicGroupOut(
        id=str(group.id),
        name=group.name,
        description=group.description,
        expression_ast=group.expression_ast or {},
        owner=group.owner,
        priority=group.priority,
        active=group.is_active,
        version=group.expression_version,
        created_at=group.created_at,
        updated_at=group.updated_at,
        field_paths=field_paths,
    )


@router.post("", response_model=DynamicGroupOut, status_code=status.HTTP_201_CREATED)
def create_group(
    payload: DynamicGroupCreateRequest,
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DynamicGroupOut:
    rule_dict = payload.expression_ast.model_dump(mode="json")
    group = DeviceGroup(
        tenant_id=db.tenant.id,
        name=payload.name,
        description=payload.description,
        expression_ast=rule_dict,
        owner=payload.owner,
        priority=payload.priority,
        is_active=payload.active,
        membership_mode=DeviceGroupMembershipMode.dynamic,
    )
    db.db.add(group)
    db.db.flush()
    refresh_group_field_index(db.db, group, payload.expression_ast)
    db.db.commit()
    db.db.refresh(group)
    return _group_to_out(group)


@router.get("/{group_id}", response_model=DynamicGroupOut)
def get_group(
    group_id: str,
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DynamicGroupOut:
    group = _get_group_or_404(db, group_id)
    return _group_to_out(group)


@router.put("/{group_id}", response_model=DynamicGroupOut)
def update_group(
    group_id: str,
    payload: DynamicGroupUpdateRequest,
    recompute: bool = Query(True),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> DynamicGroupOut:
    group = _get_group_or_404(db, group_id)
    if payload.name is not None:
        group.name = payload.name
    if payload.description is not None:
        group.description = payload.description
    if payload.owner is not None:
        group.owner = payload.owner
    if payload.priority is not None:
        group.priority = payload.priority
    if payload.active is not None:
        group.is_active = payload.active
    if payload.expression_ast is not None:
        group.expression_ast = payload.expression_ast.model_dump(mode="json")
        refresh_group_field_index(db.db, group, payload.expression_ast)
        group.expression_version += 1
    db.db.add(group)
    db.db.commit()
    db.db.refresh(group)
    if recompute:
        recompute_group(db.db, group)
    return _group_to_out(group)


@router.post("/{group_id}/recompute", response_model=dict[str, int])
def recompute_group_endpoint(
    group_id: str,
    db: TenantScopedSession = Depends(get_scoped_session),
) -> dict[str, int]:
    group = _get_group_or_404(db, group_id)
    matched = recompute_group(db.db, group)
    return {"matched": matched}


@router.get("/{group_id}/devices", response_model=MembershipListResponse)
def list_memberships(
    group_id: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: TenantScopedSession = Depends(get_scoped_session),
) -> MembershipListResponse:
    group = _get_group_or_404(db, group_id)
    stmt = (
        select(DeviceGroupMembership)
        .where(
            DeviceGroupMembership.group_id == group.id,
            DeviceGroupMembership.tenant_id == group.tenant_id,
        )
        .limit(limit)
        .offset(offset)
    )
    memberships = db.db.scalars(stmt).all()
    items = [
        MembershipOut(
            group_id=str(m.group_id),
            device_id=str(m.device_id),
            matched=m.matched,
            matched_at=m.matched_at,
            reason=m.reason,
            version=m.group_expression_version or 0,
        )
        for m in memberships
    ]
    return MembershipListResponse(items=items, limit=limit, offset=offset)


@router.get("/{group_id}/devices/{device_id}/why", response_model=MembershipOut)
def membership_why(
    group_id: str,
    device_id: str,
    db: TenantScopedSession = Depends(get_scoped_session),
) -> MembershipOut:
    group = _get_group_or_404(db, group_id)
    membership = db.db.scalar(
        select(DeviceGroupMembership).where(
            DeviceGroupMembership.group_id == group.id,
            DeviceGroupMembership.device_id == device_id,
            DeviceGroupMembership.tenant_id == group.tenant_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Membership not found")
    return MembershipOut(
        group_id=str(membership.group_id),
        device_id=str(membership.device_id),
        matched=membership.matched,
        matched_at=membership.matched_at,
        reason=membership.reason,
        version=membership.group_expression_version or 0,
    )


@router.post("/preview", response_model=PreviewResponse)
def preview_groups(
    payload: PreviewRequest,
    db: TenantScopedSession = Depends(get_scoped_session),
) -> PreviewResponse:
    data = preview_group(db.db, str(db.tenant.id), payload.expression_ast, payload.limit)
    return PreviewResponse(**data)


@router.post("/devices/{device_id}/events", response_model=list[MembershipOut])
def device_event(
    device_id: str,
    payload: DeviceEventRequest,
    db: TenantScopedSession = Depends(get_scoped_session),
) -> list[MembershipOut]:
    updated = evaluate_device_event(db.db, str(db.tenant.id), device_id, payload.changed_fields)
    return [
        MembershipOut(
            group_id=str(m.group_id),
            device_id=str(m.device_id),
            matched=m.matched,
            matched_at=m.matched_at,
            reason=m.reason,
            version=m.group_expression_version or 0,
        )
        for m in updated
    ]
