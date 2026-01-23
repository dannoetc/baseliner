from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import sqlalchemy as sa
from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from baseliner_server.db.models import (
    Device,
    DeviceStatus,
    DynamicGroup,
    DynamicGroupFieldIndex,
    DynamicGroupMembership,
)

from .compiler import compile_rule_to_sql, extract_field_paths, flatten_fields
from .evaluator import evaluate_rule
from .models import Rule

RULE_ADAPTER = TypeAdapter(Rule)


def _device_payload(device: Device) -> dict[str, Any]:
    base: dict[str, Any] = {}
    if getattr(device, "device_attributes", None):
        base.update(device.device_attributes or {})
    base.setdefault("device", {})
    base.setdefault("os", {})
    base["device"].update(
        {
            "id": str(device.id),
            "hostname": device.hostname,
            "device_key": device.device_key,
            "arch": device.arch,
            "agent_version": device.agent_version,
        }
    )
    base["os"].update({"name": device.os, "version": device.os_version})
    base["tags"] = device.tags
    base["enrollment_status"] = getattr(device, "status", None)
    base["last_seen_at"] = device.last_seen_at
    base["enrolled_at"] = device.enrolled_at
    return base


def _parse_rule(group: DynamicGroup) -> Rule:
    return RULE_ADAPTER.validate_python(group.expression_ast)


def refresh_group_field_index(db: Session, group: DynamicGroup, rule: Rule) -> list[str]:
    field_paths = flatten_fields(extract_field_paths(rule))
    db.query(DynamicGroupFieldIndex).filter(
        DynamicGroupFieldIndex.group_id == group.id,
        DynamicGroupFieldIndex.tenant_id == group.tenant_id,
    ).delete()
    for path in field_paths:
        db.add(
            DynamicGroupFieldIndex(
                tenant_id=group.tenant_id,
                group_id=group.id,
                field_path=path,
            )
        )
    return field_paths


def _upsert_membership(
    db: Session,
    group: DynamicGroup,
    device: Device,
    matched: bool,
    reason: dict[str, Any],
) -> DynamicGroupMembership:
    membership = db.scalar(
        select(DynamicGroupMembership).where(
            DynamicGroupMembership.group_id == group.id,
            DynamicGroupMembership.device_id == device.id,
            DynamicGroupMembership.tenant_id == group.tenant_id,
        )
    )
    matched_at = datetime.now(timezone.utc) if matched else None
    if membership is None:
        membership = DynamicGroupMembership(
            tenant_id=group.tenant_id,
            group_id=group.id,
            device_id=device.id,
        )
    membership.matched = matched
    membership.matched_at = matched_at
    membership.reason = reason
    membership.version = group.version
    db.add(membership)
    return membership


def recompute_group(db: Session, group: DynamicGroup) -> int:
    rule = _parse_rule(group)
    devices = db.scalars(
        select(Device).where(
            Device.tenant_id == group.tenant_id, Device.status != DeviceStatus.deleted
        )
    ).all()
    count = 0
    for device in devices:
        payload = _device_payload(device)
        matched, reason = evaluate_rule(rule, payload)
        _upsert_membership(db, group, device, matched, reason)
        if matched:
            count += 1
    db.commit()
    return count


def recompute_group_sql(db: Session, group: DynamicGroup) -> list[str]:
    rule = _parse_rule(group)
    clause = compile_rule_to_sql(rule)
    device_ids = [
        str(did)
        for did in db.scalars(
            select(Device.id).where(Device.tenant_id == group.tenant_id, clause)
        ).all()
    ]
    return device_ids


def evaluate_device_event(
    db: Session, tenant_id: str, device_id: str, changed_fields: list[str]
) -> list[DynamicGroupMembership]:
    device = db.get(Device, device_id)
    if device is None or str(device.tenant_id) != str(tenant_id):
        return []
    changed_fields = [f for f in changed_fields if f]
    if not changed_fields:
        return []
    group_ids = db.scalars(
        select(DynamicGroupFieldIndex.group_id).where(
            DynamicGroupFieldIndex.tenant_id == tenant_id,
            DynamicGroupFieldIndex.field_path.in_(changed_fields),
        )
    ).all()
    if not group_ids:
        return []
    groups = db.scalars(
        select(DynamicGroup).where(
            DynamicGroup.tenant_id == tenant_id,
            DynamicGroup.id.in_(group_ids),
            DynamicGroup.is_active.is_(True),
        )
    ).all()
    payload = _device_payload(device)
    updated: list[DynamicGroupMembership] = []
    for group in groups:
        rule = _parse_rule(group)
        matched, reason = evaluate_rule(rule, payload)
        updated.append(_upsert_membership(db, group, device, matched, reason))
    db.commit()
    return updated


def preview_group(db: Session, tenant_id: str, rule: Rule, limit: int = 10) -> dict[str, Any]:
    clause = compile_rule_to_sql(rule)
    stmt = select(Device.id).where(Device.tenant_id == tenant_id, clause).limit(limit)
    device_ids = [str(row) for row in db.scalars(stmt).all()]
    count_stmt = (
        select(sa.func.count()).select_from(Device).where(Device.tenant_id == tenant_id, clause)
    )
    total = db.scalar(count_stmt) or 0
    return {"count": total, "device_ids": device_ids}
