from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

import sqlalchemy as sa
from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from baseliner_server.db.models import (
    Device,
    DeviceGroup,
    DeviceGroupFieldIndex,
    DeviceGroupMembership,
    DeviceGroupMembershipMode,
    DeviceStatus,
)
from baseliner_server.schemas.device_group_rules import (
    AndRule,
    ComparisonRule,
    ExistsRule,
    NotRule,
    OrRule,
    RegexRule,
    Rule,
    SemverRule,
    SetRule,
    StringRule,
    TemporalRule,
)

from .compiler import compile_rule_to_sql, extract_field_paths, flatten_fields
from .evaluator import EvaluationError, evaluate_rule

RULE_ADAPTER = TypeAdapter(Rule)
LOGGER = logging.getLogger(__name__)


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


def _parse_rule(group: DeviceGroup) -> Rule:
    if group.expression_ast is None:
        raise ValueError("Device group does not define an expression_ast")
    return RULE_ADAPTER.validate_python(group.expression_ast)


def refresh_group_field_index(db: Session, group: DeviceGroup, rule: Rule) -> list[str]:
    field_paths = flatten_fields(extract_field_paths(rule))
    db.query(DeviceGroupFieldIndex).filter(
        DeviceGroupFieldIndex.group_id == group.id,
        DeviceGroupFieldIndex.tenant_id == group.tenant_id,
    ).delete()
    for path in field_paths:
        db.add(
            DeviceGroupFieldIndex(
                tenant_id=group.tenant_id,
                group_id=group.id,
                field_path=path,
            )
        )
    return field_paths


def _upsert_membership(
    db: Session,
    group: DeviceGroup,
    device: Device,
    matched: bool,
    reason: dict[str, Any] | None,
) -> DeviceGroupMembership:
    membership = db.scalar(
        select(DeviceGroupMembership).where(
            DeviceGroupMembership.group_id == group.id,
            DeviceGroupMembership.device_id == device.id,
            DeviceGroupMembership.tenant_id == group.tenant_id,
        )
    )
    matched_at = datetime.now(timezone.utc) if matched else None
    if membership is None:
        membership = DeviceGroupMembership(
            tenant_id=group.tenant_id,
            group_id=group.id,
            device_id=device.id,
        )
    membership.matched = matched
    membership.matched_at = matched_at
    membership.reason = reason
    membership.group_expression_version = group.expression_version
    db.add(membership)
    return membership


def _rule_sql_supported(rule: Rule, dialect: str) -> bool:
    if isinstance(rule, (ComparisonRule, StringRule, SetRule, ExistsRule)):
        return True
    if isinstance(rule, (RegexRule, SemverRule, TemporalRule)):
        return dialect == "postgresql"
    if isinstance(rule, (AndRule, OrRule, NotRule)):
        return True
    return False


def _compile_candidate_clause(rule: Rule, dialect: str) -> tuple[sa.ClauseElement | None, bool]:
    if isinstance(rule, AndRule):
        clauses: list[sa.ClauseElement] = []
        full = True
        for child in rule.clauses:
            child_clause, child_full = _compile_candidate_clause(child, dialect)
            if child_clause is not None:
                clauses.append(child_clause)
            if not child_full:
                full = False
        if not clauses:
            return None, False
        return sa.and_(*clauses), full
    if isinstance(rule, OrRule):
        or_clauses: list[sa.ClauseElement] = []
        for child in rule.clauses:
            child_clause, child_full = _compile_candidate_clause(child, dialect)
            if child_clause is None or not child_full:
                return None, False
            or_clauses.append(child_clause)
        return sa.or_(*or_clauses), True
    if isinstance(rule, NotRule):
        clause, full = _compile_candidate_clause(rule.clause, dialect)
        if clause is None or not full:
            return None, False
        return sa.not_(clause), True
    if not _rule_sql_supported(rule, dialect):
        return None, False
    try:
        return compile_rule_to_sql(rule), True
    except Exception:  # pragma: no cover - defensive guard for SQL compilation errors
        return None, False


def _bulk_sync_memberships(
    db: Session, group: DeviceGroup, matched_device_ids: Iterable[uuid.UUID]
) -> int:
    matched_ids = list({uuid.UUID(str(device_id)) for device_id in matched_device_ids})
    now = datetime.now(timezone.utc)

    db.execute(
        sa.update(DeviceGroupMembership)
        .where(
            DeviceGroupMembership.tenant_id == group.tenant_id,
            DeviceGroupMembership.group_id == group.id,
        )
        .values(
            matched=False,
            matched_at=None,
            reason=None,
            group_expression_version=group.expression_version,
        )
    )

    if matched_ids:
        db.execute(
            sa.update(DeviceGroupMembership)
            .where(
                DeviceGroupMembership.tenant_id == group.tenant_id,
                DeviceGroupMembership.group_id == group.id,
                DeviceGroupMembership.device_id.in_(matched_ids),
            )
            .values(
                matched=True,
                matched_at=now,
                reason=None,
                group_expression_version=group.expression_version,
            )
        )
        existing_ids = set(
            db.scalars(
                select(DeviceGroupMembership.device_id).where(
                    DeviceGroupMembership.tenant_id == group.tenant_id,
                    DeviceGroupMembership.group_id == group.id,
                    DeviceGroupMembership.device_id.in_(matched_ids),
                )
            ).all()
        )
        missing_ids = [device_id for device_id in matched_ids if device_id not in existing_ids]
        if missing_ids:
            db.bulk_save_objects(
                [
                    DeviceGroupMembership(
                        tenant_id=group.tenant_id,
                        group_id=group.id,
                        device_id=device_id,
                        matched=True,
                        matched_at=now,
                        reason=None,
                        group_expression_version=group.expression_version,
                    )
                    for device_id in missing_ids
                ]
            )
    return len(matched_ids)


def recompute_group(db: Session, group: DeviceGroup) -> int:
    if group.membership_mode != DeviceGroupMembershipMode.dynamic:
        raise ValueError("Group is not dynamic")
    rule = _parse_rule(group)
    dialect = db.get_bind().dialect.name

    matched_ids: set[uuid.UUID] = set()
    try:
        matched_ids = set(recompute_group_sql(db, group))
    except ValueError:
        clause, full_sql = _compile_candidate_clause(rule, dialect)
        if clause is None:
            LOGGER.info(
                "dynamic_group_sql_fallback",
                extra={"group_id": str(group.id), "reason": "unsupported_rule"},
            )
        elif not full_sql:
            LOGGER.info(
                "dynamic_group_sql_fallback",
                extra={"group_id": str(group.id), "reason": "partial_sql_only"},
            )
        stmt = select(Device).where(
            Device.tenant_id == group.tenant_id,
            Device.status != DeviceStatus.deleted,
        )
        if clause is not None:
            stmt = stmt.where(clause)
        for device in db.scalars(stmt).all():
            payload = _device_payload(device)
            try:
                matched, _reason = evaluate_rule(rule, payload)
            except EvaluationError:
                LOGGER.warning(
                    "dynamic_group_python_evaluation_failed",
                    extra={"group_id": str(group.id), "device_id": str(device.id)},
                )
                matched = False
            if matched:
                matched_ids.add(device.id)

    count = _bulk_sync_memberships(db, group, matched_ids)
    group.last_evaluated_at = datetime.now(timezone.utc)
    db.add(group)
    db.commit()
    return count


def recompute_group_sql(db: Session, group: DeviceGroup) -> list[uuid.UUID]:
    rule = _parse_rule(group)
    dialect = db.get_bind().dialect.name
    clause, full_sql = _compile_candidate_clause(rule, dialect)
    if clause is None or not full_sql:
        raise ValueError("Rule requires Python evaluation")
    return [
        uuid.UUID(str(did))
        for did in db.scalars(
            select(Device.id).where(
                Device.tenant_id == group.tenant_id,
                Device.status != DeviceStatus.deleted,
                clause,
            )
        ).all()
    ]


def evaluate_device_event(
    db: Session, tenant_id: str, device_id: str, changed_fields: list[str]
) -> list[DeviceGroupMembership]:
    device = db.get(Device, device_id)
    if device is None or str(device.tenant_id) != str(tenant_id):
        return []
    changed_fields = [f for f in changed_fields if f]
    if not changed_fields:
        return []
    group_ids = db.scalars(
        select(DeviceGroupFieldIndex.group_id).where(
            DeviceGroupFieldIndex.tenant_id == tenant_id,
            DeviceGroupFieldIndex.field_path.in_(changed_fields),
        )
    ).all()
    if not group_ids:
        return []
    groups = db.scalars(
        select(DeviceGroup).where(
            DeviceGroup.tenant_id == tenant_id,
            DeviceGroup.id.in_(group_ids),
            DeviceGroup.is_active.is_(True),
            DeviceGroup.membership_mode == DeviceGroupMembershipMode.dynamic,
        )
    ).all()
    payload = _device_payload(device)
    updated: list[DeviceGroupMembership] = []
    for group in groups:
        rule = _parse_rule(group)
        try:
            matched, _reason = evaluate_rule(rule, payload)
        except EvaluationError:
            LOGGER.warning(
                "dynamic_group_device_event_evaluation_failed",
                extra={"group_id": str(group.id), "device_id": str(device.id)},
            )
            matched = False
        updated.append(_upsert_membership(db, group, device, matched, None))
        group.last_evaluated_at = datetime.now(timezone.utc)
        db.add(group)
    db.commit()
    return updated


def preview_group(db: Session, tenant_id: str, rule: Rule, limit: int = 10) -> dict[str, Any]:
    dialect = db.get_bind().dialect.name
    clause, full_sql = _compile_candidate_clause(rule, dialect)
    base_stmt = select(Device).where(
        Device.tenant_id == tenant_id,
        Device.status != DeviceStatus.deleted,
    )
    if full_sql and clause is not None:
        stmt = select(Device.id).where(
            Device.tenant_id == tenant_id,
            Device.status != DeviceStatus.deleted,
            clause,
        )
        device_ids = [str(row) for row in db.scalars(stmt.limit(limit)).all()]
        count_stmt = (
            select(sa.func.count())
            .select_from(Device)
            .where(
                Device.tenant_id == tenant_id,
                Device.status != DeviceStatus.deleted,
                clause,
            )
        )
        total = db.scalar(count_stmt) or 0
        return {"count": total, "device_ids": device_ids}

    stmt = base_stmt
    if clause is not None:
        stmt = stmt.where(clause)
    matched_ids: list[str] = []
    total = 0
    for device in db.scalars(stmt).all():
        payload = _device_payload(device)
        try:
            matched, _reason = evaluate_rule(rule, payload)
        except EvaluationError:
            matched = False
        if matched:
            total += 1
            if len(matched_ids) < limit:
                matched_ids.append(str(device.id))
    return {"count": total, "device_ids": matched_ids}


def explain_membership(db: Session, group: DeviceGroup, device: Device) -> DeviceGroupMembership:
    rule = _parse_rule(group)
    matched, reason = evaluate_rule(rule, _device_payload(device))
    membership = _upsert_membership(db, group, device, matched, reason)
    group.last_evaluated_at = datetime.now(timezone.utc)
    db.add(group)
    return membership
