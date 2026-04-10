from __future__ import annotations

from datetime import datetime, timezone

import pytest
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Device, DeviceGroup, DeviceGroupMembership
from baseliner_server.dynamic_groups.compiler import (
    compile_rule_to_sql,
    compile_where_clause,
    extract_field_paths,
)
from baseliner_server.dynamic_groups.evaluator import EvaluationError, evaluate_rule
from baseliner_server.dynamic_groups.services import (
    _device_payload,
    evaluate_device_event,
    preview_group,
    recompute_group,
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


def test_sql_vs_evaluator_equivalence(db):
    devices = [
        Device(
            tenant_id=DEFAULT_TENANT_ID,
            device_key="sql-1",
            hostname="win-alpha",
            os="windows",
            os_version="11.0.0",
            arch="x64",
            agent_version="1.0.0",
            tags={},
            device_attributes={},
            enrolled_at=datetime.now(timezone.utc),
            last_seen_at=datetime.now(timezone.utc),
            auth_token_hash="hash",
        ),
        Device(
            tenant_id=DEFAULT_TENANT_ID,
            device_key="sql-2",
            hostname="linux-beta",
            os="linux",
            os_version="6.0.0",
            arch="x64",
            agent_version="1.0.0",
            tags={},
            device_attributes={},
            enrolled_at=datetime.now(timezone.utc),
            last_seen_at=datetime.now(timezone.utc),
            auth_token_hash="hash",
        ),
    ]
    db.add_all(devices)
    db.commit()

    rule = RULE_ADAPTER.validate_python(
        {
            "op": "and",
            "clauses": [
                {"op": "=", "field": "os.name", "value": "windows"},
                {"op": "contains", "field": "device.hostname", "value": "win"},
            ],
        }
    )

    clause_sql = compile_rule_to_sql(rule)
    sql_ids = {
        str(did)
        for did in db.scalars(
            select(Device.id).where(Device.tenant_id == DEFAULT_TENANT_ID, clause_sql)
        ).all()
    }
    eval_ids = set()
    for device in db.scalars(select(Device).where(Device.tenant_id == DEFAULT_TENANT_ID)).all():
        matched, _reason = evaluate_rule(rule, _device_payload(device))
        if matched:
            eval_ids.add(str(device.id))

    assert sql_ids == eval_ids


def test_string_contains_evaluator_is_case_insensitive():
    rule = RULE_ADAPTER.validate_python(
        {"op": "contains", "field": "os.name", "value": "windows"}
    )
    matched, reason = evaluate_rule(rule, {"os": {"name": "Windows 11 Pro"}})
    assert matched is True
    assert reason["matched"] is True


def test_preview_group_contains_is_case_insensitive(db):
    devices = [
        Device(
            tenant_id=DEFAULT_TENANT_ID,
            device_key="preview-1",
            hostname="DESKTOP-WIN-01",
            os="Windows 11 Pro",
            os_version="11.0.0",
            arch="x64",
            agent_version="1.0.0",
            tags={},
            device_attributes={},
            enrolled_at=datetime.now(timezone.utc),
            last_seen_at=datetime.now(timezone.utc),
            auth_token_hash="hash",
        ),
        Device(
            tenant_id=DEFAULT_TENANT_ID,
            device_key="preview-2",
            hostname="linux-beta",
            os="Ubuntu Linux",
            os_version="24.04",
            arch="x64",
            agent_version="1.0.0",
            tags={},
            device_attributes={},
            enrolled_at=datetime.now(timezone.utc),
            last_seen_at=datetime.now(timezone.utc),
            auth_token_hash="hash",
        ),
    ]
    db.add_all(devices)
    db.commit()

    os_rule = RULE_ADAPTER.validate_python(
        {"op": "contains", "field": "os.name", "value": "windows"}
    )
    os_preview = preview_group(db, str(DEFAULT_TENANT_ID), os_rule, limit=10)
    assert os_preview["count"] == 1
    assert os_preview["device_ids"] == [str(devices[0].id)]

    hostname_rule = RULE_ADAPTER.validate_python(
        {"op": "contains", "field": "device.hostname", "value": "desktop"}
    )
    hostname_preview = preview_group(db, str(DEFAULT_TENANT_ID), hostname_rule, limit=10)
    assert hostname_preview["count"] == 1
    assert hostname_preview["device_ids"] == [str(devices[0].id)]


def test_missing_fields_are_unmatched():
    rule = RULE_ADAPTER.validate_python({"op": "=", "field": "device.hostname", "value": "x"})
    matched, reason = evaluate_rule(rule, {"os": {"name": "linux"}})
    assert matched is False
    assert reason["matched"] is False


def test_bad_semver_raises():
    rule = RULE_ADAPTER.validate_python(
        {"op": "semver_gte", "field": "os.version", "value": "1.2.3"}
    )
    with pytest.raises(EvaluationError):
        evaluate_rule(rule, {"os": {"version": "not-a-version"}})


def test_temporal_parse_error_raises():
    rule = RULE_ADAPTER.validate_python(
        {"op": "within_last", "field": "last_seen_at", "value": "nonsense"}
    )
    with pytest.raises(EvaluationError):
        evaluate_rule(rule, {"last_seen_at": "2024-01-01T00:00:00Z"})


def test_regex_validation():
    RULE_ADAPTER.validate_python({"op": "regex", "field": "device.hostname", "value": "^[a-z]+$"})
    with pytest.raises(ValueError):
        RULE_ADAPTER.validate_python({"op": "regex", "field": "device.hostname", "value": "(.+)+"})


def test_recompute_marks_unmatched(db):
    devices = [
        Device(
            tenant_id=DEFAULT_TENANT_ID,
            device_key="recompute-1",
            hostname="alpha",
            os="windows",
            os_version="11.0.0",
            arch="x64",
            agent_version="1.0.0",
            tags={},
            device_attributes={},
            enrolled_at=datetime.now(timezone.utc),
            last_seen_at=datetime.now(timezone.utc),
            auth_token_hash="hash",
        ),
        Device(
            tenant_id=DEFAULT_TENANT_ID,
            device_key="recompute-2",
            hostname="beta",
            os="linux",
            os_version="6.0.0",
            arch="x64",
            agent_version="1.0.0",
            tags={},
            device_attributes={},
            enrolled_at=datetime.now(timezone.utc),
            last_seen_at=datetime.now(timezone.utc),
            auth_token_hash="hash",
        ),
    ]
    db.add_all(devices)
    db.flush()

    rule = RULE_ADAPTER.validate_python({"op": "=", "field": "os.name", "value": "windows"})
    group = DeviceGroup(
        tenant_id=DEFAULT_TENANT_ID,
        name="Windows only",
        membership_mode="dynamic",
        expression_ast=rule.model_dump(mode="json"),
    )
    db.add(group)
    db.flush()
    db.add(
        DeviceGroupMembership(
            tenant_id=DEFAULT_TENANT_ID,
            group_id=group.id,
            device_id=devices[1].id,
            matched=True,
        )
    )
    db.commit()

    recompute_group(db, group)

    memberships = db.scalars(
        select(DeviceGroupMembership).where(DeviceGroupMembership.group_id == group.id)
    ).all()
    matched_by_device = {m.device_id: m.matched for m in memberships}
    assert matched_by_device[devices[0].id] is True
    assert matched_by_device[devices[1].id] is False
