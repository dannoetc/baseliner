from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy import select

from baseliner_server.api.deps import get_scoped_session, require_admin
from baseliner_server.core.tenancy import TenantScopedSession
from baseliner_server.db.models import (
    Device,
    DeviceGroup,
    DeviceGroupMembership,
    DeviceGroupMembershipMode,
)

from .compiler import extract_field_paths, flatten_fields
from .models import Rule
from .services import (
    evaluate_device_event,
    explain_membership,
    preview_group,
    recompute_group,
    refresh_group_field_index,
)

router = APIRouter(prefix="/groups", tags=["dynamic-groups"], dependencies=[Depends(require_admin)])

RULE_ADAPTER = TypeAdapter(Rule)

_UI_COMPARISON_MAP: dict[str, str] = {
    "eq": "=",
    "ne": "!=",
    "lt": "<",
    "gt": ">",
    "lte": "<=",
    "gte": ">=",
}
_UI_FIELD_MAP: dict[str, str] = {
    "device.os": "os.name",
    "device.os_version": "os.version",
    "device.last_seen_at": "last_seen_at",
    "device.enrolled_at": "enrolled_at",
    "device.tags": "tags",
}
_INTERNAL_FIELD_MAP: dict[str, str] = {v: k for k, v in _UI_FIELD_MAP.items()}


def _map_field_to_internal(field: str) -> str:
    if field.startswith("device_attributes."):
        return field[len("device_attributes.") :]
    return _UI_FIELD_MAP.get(field, field)


def _map_field_to_ui(field: str) -> str:
    if field in _INTERNAL_FIELD_MAP:
        return _INTERNAL_FIELD_MAP[field]
    if field.startswith("device."):
        return field
    if field.startswith("os."):
        return field
    if field in ("tags", "last_seen_at", "enrolled_at"):
        return _INTERNAL_FIELD_MAP.get(field, field)
    return f"device_attributes.{field}"


def _ui_rule_to_internal(rule: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(rule, dict):
        raise ValueError("Rule must be an object")
    rule_type = rule.get("rule")
    if rule_type in ("and", "or"):
        clauses = rule.get("clauses") or []
        return {"op": rule_type, "clauses": [_ui_rule_to_internal(c) for c in clauses]}
    if rule_type == "not":
        return {"op": "not", "clause": _ui_rule_to_internal(rule.get("clause") or {})}
    if rule_type != "comparison":
        raise ValueError(f"Unsupported rule type: {rule_type}")

    operator = str(rule.get("operator") or "")
    field = _map_field_to_internal(str(rule.get("field") or ""))
    value = rule.get("value")

    if operator in _UI_COMPARISON_MAP:
        return {"op": _UI_COMPARISON_MAP[operator], "field": field, "value": value}
    if operator == "contains":
        return {"op": "contains", "field": field, "value": value}
    if operator == "not_contains":
        return {"op": "not", "clause": {"op": "contains", "field": field, "value": value}}
    if operator in ("in", "not_in"):
        return {"op": operator, "field": field, "value": value or []}
    if operator in ("exists", "not_exists"):
        return {"op": operator, "field": field}
    if operator == "regex":
        return {"op": "regex", "field": field, "value": value}
    if operator in ("within_last", "older_than"):
        return {"op": operator, "field": field, "value": value}
    if operator in ("semver_gt", "semver_gte", "semver_lt", "semver_lte"):
        return {"op": operator, "field": field, "value": value}
    if operator == "semver_eq":
        return {
            "op": "and",
            "clauses": [
                {"op": "semver_gte", "field": field, "value": value},
                {"op": "semver_lte", "field": field, "value": value},
            ],
        }
    raise ValueError(f"Unsupported operator: {operator}")


def _internal_rule_to_ui(rule: Rule | dict[str, Any]) -> dict[str, Any]:
    if not isinstance(rule, dict):
        rule_dict = rule.model_dump(mode="json")
    else:
        rule_dict = rule
    op = rule_dict.get("op")
    if op in ("and", "or"):
        return {
            "rule": op,
            "clauses": [_internal_rule_to_ui(c) for c in rule_dict.get("clauses") or []],
        }
    if op == "not":
        clause = _internal_rule_to_ui(rule_dict.get("clause") or {})
        if clause.get("rule") == "comparison" and clause.get("operator") == "contains":
            clause["operator"] = "not_contains"
            return clause
        return {"rule": "not", "clause": clause}

    field = _map_field_to_ui(str(rule_dict.get("field") or ""))
    value = rule_dict.get("value")

    if op in ("=", "!=", "<", "<=", ">", ">="):
        reverse = {v: k for k, v in _UI_COMPARISON_MAP.items()}
        return {"rule": "comparison", "operator": reverse[op], "field": field, "value": value}
    if op in ("contains", "starts_with", "ends_with"):
        return {"rule": "comparison", "operator": "contains", "field": field, "value": value}
    if op in ("in", "not_in"):
        return {"rule": "comparison", "operator": op, "field": field, "value": value}
    if op in ("exists", "not_exists"):
        return {"rule": "comparison", "operator": op, "field": field}
    if op == "regex":
        return {"rule": "comparison", "operator": "regex", "field": field, "value": value}
    if op in ("within_last", "older_than"):
        return {"rule": "comparison", "operator": op, "field": field, "value": value}
    if op in ("semver_gt", "semver_gte", "semver_lt", "semver_lte"):
        return {"rule": "comparison", "operator": op, "field": field, "value": value}
    return {"rule": "comparison", "operator": "eq", "field": field, "value": value}


def _internal_reason_to_ui(reason: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(reason, dict):
        return {"rule": "comparison", "operator": "eq", "field": "", "value": None}
    op = reason.get("op")
    matched = reason.get("matched")
    if op in ("and", "or"):
        return {
            "rule": op,
            "matched": matched,
            "clauses": [_internal_reason_to_ui(c) for c in reason.get("children") or []],
        }
    if op == "not":
        return {
            "rule": "not",
            "matched": matched,
            "clause": _internal_reason_to_ui(reason.get("child") or {}),
        }

    field = _map_field_to_ui(str(reason.get("field") or ""))
    value = reason.get("value")
    operator = "eq"
    if op in ("=", "!=", "<", "<=", ">", ">="):
        reverse = {v: k for k, v in _UI_COMPARISON_MAP.items()}
        operator = reverse[op]
    elif op in ("contains", "in", "not_in", "exists", "not_exists", "regex"):
        operator = op
    elif op in ("within_last", "older_than"):
        operator = op
    elif op in ("semver_gt", "semver_gte", "semver_lt", "semver_lte"):
        operator = op
    return {
        "rule": "comparison",
        "matched": matched,
        "operator": operator,
        "field": field,
        "value": value,
        "device_value": reason.get("device_value"),
    }


class DynamicGroupCreateRequest(BaseModel):
    name: str
    description: str | None = None
    expression_ast: dict[str, Any]
    owner: str | None = None
    priority: int = 0
    active: bool = True


class DynamicGroupUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    expression_ast: dict[str, Any] | None = None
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
    expression_ast: dict[str, Any]
    limit: int = 10


class PreviewResponse(BaseModel):
    matched_device_ids: list[str] = Field(default_factory=list)
    total_matched: int = 0
    sample_size: int = 0
    count: int | None = None
    device_ids: list[str] = Field(default_factory=list)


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
    ui_rule = _internal_rule_to_ui(rule)
    return DynamicGroupOut(
        id=str(group.id),
        name=group.name,
        description=group.description,
        expression_ast=ui_rule,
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
    try:
        internal_rule_dict = _ui_rule_to_internal(payload.expression_ast)
        rule = RULE_ADAPTER.validate_python(internal_rule_dict)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    rule_dict = rule.model_dump(mode="json")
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
        try:
            internal_rule_dict = _ui_rule_to_internal(payload.expression_ast)
            rule = RULE_ADAPTER.validate_python(internal_rule_dict)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        group.expression_ast = rule.model_dump(mode="json")
        refresh_group_field_index(db.db, group, rule)
        group.expression_version += 1
    db.db.add(group)
    db.db.commit()
    db.db.refresh(group)
    if recompute:
        recompute_group(db.db, group)
    return _group_to_out(group)


@router.delete("/{group_id}", status_code=status.HTTP_200_OK)
def delete_group(
    group_id: str,
    db: TenantScopedSession = Depends(get_scoped_session),
) -> dict[str, bool]:
    group = _get_group_or_404(db, group_id)
    db.db.delete(group)
    db.db.commit()
    return {"deleted": True}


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
    device = db.db.get(Device, device_id)
    if device is None or str(device.tenant_id) != str(group.tenant_id):
        raise HTTPException(status_code=404, detail="Device not found")
    if group.membership_mode == DeviceGroupMembershipMode.dynamic:
        membership = explain_membership(db.db, group, device)
        db.db.commit()
    return MembershipOut(
        group_id=str(membership.group_id),
        device_id=str(membership.device_id),
        matched=membership.matched,
        matched_at=membership.matched_at,
        reason=_internal_reason_to_ui(membership.reason),
        version=membership.group_expression_version or 0,
    )


@router.post("/preview", response_model=PreviewResponse)
def preview_groups(
    payload: PreviewRequest,
    db: TenantScopedSession = Depends(get_scoped_session),
) -> PreviewResponse:
    try:
        internal_rule_dict = _ui_rule_to_internal(payload.expression_ast)
        rule = RULE_ADAPTER.validate_python(internal_rule_dict)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    data = preview_group(db.db, str(db.tenant.id), rule, payload.limit)
    device_ids = data.get("device_ids", [])
    count = data.get("count", 0)
    return PreviewResponse(
        matched_device_ids=device_ids,
        total_matched=count,
        sample_size=len(device_ids),
        count=count,
        device_ids=device_ids,
    )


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
