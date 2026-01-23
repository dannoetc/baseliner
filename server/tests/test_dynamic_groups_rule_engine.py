from __future__ import annotations

from datetime import datetime, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Device, DeviceGroup, DeviceGroupMembership
from baseliner_server.dynamic_groups.compiler import compile_where_clause, extract_field_paths
from baseliner_server.dynamic_groups.evaluator import evaluate_rule
from baseliner_server.dynamic_groups.services import (
    evaluate_device_event,
    refresh_group_field_index,
)
from baseliner_server.schemas.device_group_rules import Rule
from pydantic import TypeAdapter
from sqlalchemy import select

RULE_ADAPTER = TypeAdapter(Rule)


def test_extract_field_paths():
    rule = RULE_ADAPTER.validate_python(
        {
            "op": "and",
            "clauses": [
                {"op": "=", "field": "os.name", "value": "windows"},
                {
                    "op": "or",
                    "clauses": [
                        {"op": "exists", "field": "tags"},
                        {"op": "=", "field": "device.hostname", "value": "alpha"},
                    ],
                },
            ],
        }
    )
    assert extract_field_paths(rule) == {"os.name", "tags", "device.hostname"}


def test_semver_evaluator():
    rule = RULE_ADAPTER.validate_python(
        {"op": "semver_gte", "field": "os.version", "value": "10.1.0"}
    )
    matched, reason = evaluate_rule(rule, {"os": {"version": "10.2.0"}})
    assert matched is True
    assert reason["matched"] is True


def test_compile_semver_sql():
    rule = RULE_ADAPTER.validate_python(
        {"op": "semver_lt", "field": "os.version", "value": "11.2.3"}
    )
    sql, _ = compile_where_clause(rule)
    assert "split_part" in sql
    assert "<" in sql


def test_incremental_evaluation_updates_membership(db):
    device = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key="dyn-1",
        hostname="dyn-host",
        os="windows",
        os_version="11.0.0",
        arch="x64",
        agent_version="1.2.3",
        tags={},
        device_attributes={},
        enrolled_at=datetime.now(timezone.utc),
        last_seen_at=datetime.now(timezone.utc),
        auth_token_hash="hash",
    )
    db.add(device)
    db.flush()

    rule = RULE_ADAPTER.validate_python({"op": "=", "field": "os.name", "value": "windows"})
    group = DeviceGroup(
        tenant_id=DEFAULT_TENANT_ID,
        name="Windows devices",
        membership_mode="dynamic",
        expression_ast=rule.model_dump(mode="json"),
    )
    db.add(group)
    db.flush()

    refresh_group_field_index(db, group, rule)
    db.commit()

    updated = evaluate_device_event(db, str(DEFAULT_TENANT_ID), str(device.id), ["os.name"])
    assert updated
    membership = db.scalar(
        select(DeviceGroupMembership).where(
            DeviceGroupMembership.group_id == group.id,
            DeviceGroupMembership.device_id == device.id,
        )
    )
    assert membership is not None
    assert membership.matched is True


def test_explainability_payload_structure():
    rule = RULE_ADAPTER.validate_python(
        {
            "op": "and",
            "clauses": [
                {"op": "=", "field": "os.name", "value": "linux"},
                {"op": "contains", "field": "tags", "value": "prod"},
            ],
        }
    )
    matched, reason = evaluate_rule(rule, {"os": {"name": "linux"}, "tags": ["prod"]})
    assert matched is True
    assert reason["op"] == "and"
    assert len(reason["children"]) == 2
