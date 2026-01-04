from datetime import timedelta, timezone

from baseliner_server.db.models import AssignmentMode, PolicyAssignment, PolicyGroupAssignment
from baseliner_server.services.policy_compiler import compile_effective_policy

from .test_device_groups_and_policy_targets import _create_device, _create_policy
from .test_policy_compiler_groups import (
    _add_membership,
    _create_group,
    _first_resource_name,
    _utcnow,
)


def test_compiler_prefers_latest_group_assignment_at_same_priority(db):
    device = _create_device(db, key="DEV-LATEST")
    group = _create_group(db, name="latest-group")
    _add_membership(db, tenant_id=group.tenant_id, group_id=group.id, device_id=device.id)

    old_policy = _create_policy(db, name="old", resource_name="OLD")
    new_policy = _create_policy(db, name="new", resource_name="NEW")

    base_time = _utcnow()
    db.add(
        PolicyGroupAssignment(
            tenant_id=group.tenant_id,
            group_id=group.id,
            policy_id=old_policy.id,
            priority=50,
            created_at=base_time,
            updated_at=base_time,
        )
    )
    db.add(
        PolicyGroupAssignment(
            tenant_id=group.tenant_id,
            group_id=group.id,
            policy_id=new_policy.id,
            priority=50,
            created_at=base_time + timedelta(seconds=5),
            updated_at=base_time + timedelta(seconds=5),
        )
    )
    db.commit()

    snap = compile_effective_policy(db, device)
    assert _first_resource_name(snap) == "NEW"


def test_compiler_device_assignment_overrides_group_at_same_priority(db):
    device = _create_device(db, key="DEV-DEVICE-WINS")
    group = _create_group(db, name="device-wins")
    _add_membership(db, tenant_id=group.tenant_id, group_id=group.id, device_id=device.id)

    direct_policy = _create_policy(db, name="direct", resource_name="DIRECT")
    group_policy = _create_policy(db, name="group", resource_name="GROUP")

    db.add(
        PolicyAssignment(
            tenant_id=device.tenant_id,
            device_id=device.id,
            policy_id=direct_policy.id,
            mode=AssignmentMode.enforce,
            priority=50,
            created_at=_utcnow(),
            updated_at=_utcnow(),
        )
    )
    db.add(
        PolicyGroupAssignment(
            tenant_id=group.tenant_id,
            group_id=group.id,
            policy_id=group_policy.id,
            priority=50,
            created_at=_utcnow(),
            updated_at=_utcnow(),
        )
    )
    db.commit()

    snap = compile_effective_policy(db, device)
    assert _first_resource_name(snap) == "DIRECT"


def test_group_assignment_ignored_if_group_inactive(db):
    device = _create_device(db, key="DEV-INACTIVE-GROUP")
    group = _create_group(db, name="inactive-group")
    _add_membership(db, tenant_id=group.tenant_id, group_id=group.id, device_id=device.id)

    group.is_active = False
    db.add(group)
    db.commit()

    inactive_policy = _create_policy(db, name="inactive", resource_name="INACTIVE")
    db.add(
        PolicyGroupAssignment(
            tenant_id=group.tenant_id,
            group_id=group.id,
            policy_id=inactive_policy.id,
            priority=100,
            created_at=_utcnow(),
            updated_at=_utcnow(),
        )
    )
    db.commit()

    snap = compile_effective_policy(db, device)
    resources = (snap.policy or {}).get("resources") or []
    assert all(r.get("name") != "INACTIVE" for r in resources)


def test_policy_group_assignment_upsert_updates_updated_at(db):
    device = _create_device(db, key="DEV-UPSERT")
    group = _create_group(db, name="upsert-group")
    _add_membership(db, tenant_id=group.tenant_id, group_id=group.id, device_id=device.id)

    policy = _create_policy(db, name="upsert", resource_name="UPSERT")

    base_time = _utcnow() - timedelta(seconds=10)
    assignment = PolicyGroupAssignment(
        tenant_id=group.tenant_id,
        group_id=group.id,
        policy_id=policy.id,
        priority=10,
        mode=AssignmentMode.enforce,
        created_at=base_time,
        updated_at=base_time,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    assignment.priority = 20
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    updated_at = assignment.updated_at
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)

    assert updated_at > base_time
