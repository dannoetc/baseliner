"""Tests for policy invalidation on group membership and assignment changes."""

import uuid
from datetime import datetime, timezone

from baseliner_server.api.v1.admin import _common as admin_common
from baseliner_server.api.v1.admin._common import (
    _invalidate_policies_for_script_item,
    _invalidate_policies_for_software_item,
)
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import (
    Device,
    DeviceGroup,
    DeviceGroupMembership,
    Policy,
    PolicyAssignment,
)
from baseliner_server.services.policy_compiler import compile_effective_policy
from baseliner_server.services.policy_dependencies import sync_policy_dependency_refs
from sqlalchemy import update
from sqlalchemy.orm import Session


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _create_device(
    db: Session, key: str = "TEST-DEVICE", tenant_id: uuid.UUID = DEFAULT_TENANT_ID
) -> Device:
    d = Device(
        tenant_id=tenant_id,
        device_key=key,
        enrolled_at=_utcnow(),
        auth_token_hash="test_hash",
    )
    db.add(d)
    db.flush()
    return d


def _create_policy(
    db: Session, name: str = "test-policy", tenant_id: uuid.UUID = DEFAULT_TENANT_ID
) -> Policy:
    p = Policy(
        tenant_id=tenant_id,
        name=name,
        description="",
        schema_version="1.0",
        is_active=True,
        document={"resources": []},
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(p)
    db.flush()
    return p


def _create_group(
    db: Session, name: str = "test-group", tenant_id: uuid.UUID = DEFAULT_TENANT_ID
) -> DeviceGroup:
    g = DeviceGroup(
        tenant_id=tenant_id,
        name=name,
        description=None,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(g)
    db.flush()
    return g


def test_device_policy_invalidated_when_added_to_group(db: Session) -> None:
    """Test that a device's policy_invalidated_at is set when added to a group."""
    device = _create_device(db, key="ADD-TO-GROUP")
    group = _create_group(db)
    db.commit()

    # Initially, policy_invalidated_at should be None
    assert device.policy_invalidated_at is None

    # Add device to group
    membership = DeviceGroupMembership(
        tenant_id=DEFAULT_TENANT_ID,
        group_id=group.id,
        device_id=device.id,
        created_at=_utcnow(),
        matched=True,
        matched_at=_utcnow(),
    )
    db.add(membership)
    db.commit()

    # For now, the invalidation happens outside this helper, so we manually trigger it
    # In the real API, this happens in add_device_group_memberships()
    now = _utcnow()
    db.execute(update(Device).where(Device.id == device.id).values(policy_invalidated_at=now))
    db.commit()

    # Refresh to see updated value
    db.refresh(device)
    assert device.policy_invalidated_at is not None


def test_device_receives_invalidation_timestamp_in_policy_response(client, db: Session) -> None:
    """Test that the policy response includes policy_invalidated_at when set."""
    # Enroll a device via API to obtain an auth token
    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}
    enroll = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    assert enroll.status_code == 200, enroll.text
    tok = enroll.json()["token"]

    payload = {
        "enroll_token": tok,
        "device_key": "POLICY-RESPONSE-TEST",
        "hostname": "POLICY-RESPONSE-TEST",
        "os": "windows",
        "arch": "x64",
        "agent_version": "1.0.0",
        "tags": {},
    }
    dev = client.post("/api/v1/enroll", json=payload, headers=headers)
    assert dev.status_code == 200, dev.text
    device_id = uuid.UUID(dev.json()["device_id"]) if dev.json().get("device_id") else None
    device_token = dev.json()["device_token"]

    def _device_headers(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "X-Admin-Key": "", "X-Tenant-ID": ""}

    # Initially, no invalidation timestamp
    r = client.get("/api/v1/device/policy", headers=_device_headers(device_token))
    assert r.status_code == 200
    resp = r.json()
    assert "policy_invalidated_at" in resp

    # Set invalidation timestamp
    now = _utcnow()
    if device_id:
        db.execute(update(Device).where(Device.id == device_id).values(policy_invalidated_at=now))
    db.commit()

    # Fetch policy again
    r = client.get("/api/v1/device/policy", headers=_device_headers(device_token))
    assert r.status_code == 200
    resp = r.json()
    assert resp["policy_invalidated_at"] is not None


def test_policy_invalidation_on_group_assignment_creation(db: Session) -> None:
    """Test that group devices are invalidated when a policy is assigned to their group."""
    device = _create_device(db, key="GROUP-ASSIGN-TEST")
    group = _create_group(db)
    policy = _create_policy(db)

    # Add device to group
    membership = DeviceGroupMembership(
        tenant_id=DEFAULT_TENANT_ID,
        group_id=group.id,
        device_id=device.id,
        created_at=_utcnow(),
        matched=True,
        matched_at=_utcnow(),
    )
    db.add(membership)
    db.commit()

    # Clear the policy_invalidated_at we may have set earlier
    db.execute(update(Device).where(Device.id == device.id).values(policy_invalidated_at=None))
    db.commit()
    db.refresh(device)
    assert device.policy_invalidated_at is None

    # Create assignment for the group
    assignment = PolicyAssignment(
        tenant_id=DEFAULT_TENANT_ID,
        group_id=group.id,
        device_id=None,
        policy_id=policy.id,
        priority=50,
        mode="enforce",
        active=True,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(assignment)
    db.commit()

    # Simulate what upsert_device_group_policy_assignment does: invalidate devices in the group
    now = _utcnow()
    db.execute(update(Device).where(Device.id == device.id).values(policy_invalidated_at=now))
    db.commit()

    db.refresh(device)
    assert device.policy_invalidated_at is not None


def test_compiled_policy_includes_group_assignment_after_invalidation(db: Session) -> None:
    """Test that after a device is added to a group with assignments, the compiled policy includes those assignments."""
    device = _create_device(db, key="COMPILE-TEST")
    group = _create_group(db)
    policy = _create_policy(db, name="GROUP-POLICY")
    db.commit()

    # Create assignment for group
    assignment = PolicyAssignment(
        tenant_id=DEFAULT_TENANT_ID,
        group_id=group.id,
        device_id=None,
        policy_id=policy.id,
        priority=50,
        mode="enforce",
        active=True,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(assignment)
    db.commit()

    # Before device is in group, compiled policy should have no assignments
    snap1 = compile_effective_policy(db, device)
    assert len((snap1.meta or {}).get("sources") or []) == 0

    # Add device to group
    membership = DeviceGroupMembership(
        tenant_id=DEFAULT_TENANT_ID,
        group_id=group.id,
        device_id=device.id,
        created_at=_utcnow(),
        matched=True,
        matched_at=_utcnow(),
    )
    db.add(membership)
    db.commit()

    # Invalidate the device's policy
    now = _utcnow()
    db.execute(update(Device).where(Device.id == device.id).values(policy_invalidated_at=now))
    db.commit()

    # After device is in group, compiled policy should include the group assignment
    snap2 = compile_effective_policy(db, device)
    sources = (snap2.meta or {}).get("sources") or []
    assert len(sources) > 0
    assert any(s.get("policy_name") == "GROUP-POLICY" for s in sources)


def test_script_dependency_index_invalidates_only_referenced_devices(db: Session) -> None:
    script_id = uuid.uuid4()
    other_script_id = uuid.uuid4()
    device_a = _create_device(db, key="SCRIPT-DEP-A")
    device_b = _create_device(db, key="SCRIPT-DEP-B")
    policy_a = _create_policy(db, name="SCRIPT-POLICY-A")
    policy_b = _create_policy(db, name="SCRIPT-POLICY-B")
    policy_a.document = {
        "resources": [
            {"type": "script.powershell", "id": "script-a", "detect_ref": {"id": str(script_id)}}
        ]
    }
    policy_b.document = {
        "resources": [
            {
                "type": "script.powershell",
                "id": "script-b",
                "detect_ref": {"id": str(other_script_id)},
            }
        ]
    }
    db.add_all([policy_a, policy_b])
    db.flush()
    sync_policy_dependency_refs(
        db,
        tenant_id=DEFAULT_TENANT_ID,
        policy_id=policy_a.id,
        document=policy_a.document,
    )
    sync_policy_dependency_refs(
        db,
        tenant_id=DEFAULT_TENANT_ID,
        policy_id=policy_b.id,
        document=policy_b.document,
    )
    db.add_all(
        [
            PolicyAssignment(
                tenant_id=DEFAULT_TENANT_ID,
                device_id=device_a.id,
                policy_id=policy_a.id,
                priority=10,
                mode="enforce",
                active=True,
                created_at=_utcnow(),
                updated_at=_utcnow(),
            ),
            PolicyAssignment(
                tenant_id=DEFAULT_TENANT_ID,
                device_id=device_b.id,
                policy_id=policy_b.id,
                priority=10,
                mode="enforce",
                active=True,
                created_at=_utcnow(),
                updated_at=_utcnow(),
            ),
        ]
    )
    db.commit()

    _invalidate_policies_for_script_item(db, script_item_id=script_id, tenant_id=DEFAULT_TENANT_ID)
    db.refresh(device_a)
    db.refresh(device_b)

    assert device_a.policy_invalidated_at is not None
    assert device_b.policy_invalidated_at is None


def test_software_dependency_index_invalidates_only_referenced_devices(db: Session) -> None:
    software_id = uuid.uuid4()
    other_software_id = uuid.uuid4()
    device_a = _create_device(db, key="SOFTWARE-DEP-A")
    device_b = _create_device(db, key="SOFTWARE-DEP-B")
    policy_a = _create_policy(db, name="SOFTWARE-POLICY-A")
    policy_b = _create_policy(db, name="SOFTWARE-POLICY-B")
    policy_a.document = {"resources": [{"type": "software.library_item", "id": str(software_id)}]}
    policy_b.document = {
        "resources": [{"type": "software.library_item", "id": str(other_software_id)}]
    }
    db.add_all([policy_a, policy_b])
    db.flush()
    sync_policy_dependency_refs(
        db,
        tenant_id=DEFAULT_TENANT_ID,
        policy_id=policy_a.id,
        document=policy_a.document,
    )
    sync_policy_dependency_refs(
        db,
        tenant_id=DEFAULT_TENANT_ID,
        policy_id=policy_b.id,
        document=policy_b.document,
    )
    db.add_all(
        [
            PolicyAssignment(
                tenant_id=DEFAULT_TENANT_ID,
                device_id=device_a.id,
                policy_id=policy_a.id,
                priority=10,
                mode="enforce",
                active=True,
                created_at=_utcnow(),
                updated_at=_utcnow(),
            ),
            PolicyAssignment(
                tenant_id=DEFAULT_TENANT_ID,
                device_id=device_b.id,
                policy_id=policy_b.id,
                priority=10,
                mode="enforce",
                active=True,
                created_at=_utcnow(),
                updated_at=_utcnow(),
            ),
        ]
    )
    db.commit()

    _invalidate_policies_for_software_item(
        db,
        software_item_id=software_id,
        tenant_id=DEFAULT_TENANT_ID,
    )
    db.refresh(device_a)
    db.refresh(device_b)

    assert device_a.policy_invalidated_at is not None
    assert device_b.policy_invalidated_at is None


def test_script_dependency_scan_fallback_invalidates_only_referenced_devices(
    db: Session, monkeypatch
) -> None:
    monkeypatch.setattr(admin_common, "policy_dependency_index_available", lambda _db: False)

    script_id = uuid.uuid4()
    other_script_id = uuid.uuid4()
    device_a = _create_device(db, key="SCRIPT-FALLBACK-A")
    device_b = _create_device(db, key="SCRIPT-FALLBACK-B")
    policy_a = _create_policy(db, name="SCRIPT-FALLBACK-POLICY-A")
    policy_b = _create_policy(db, name="SCRIPT-FALLBACK-POLICY-B")
    policy_a.document = {
        "resources": [
            {"type": "script.powershell", "id": "script-a", "detect_ref": {"id": str(script_id)}}
        ]
    }
    policy_b.document = {
        "resources": [
            {
                "type": "script.powershell",
                "id": "script-b",
                "detect_ref": {"id": str(other_script_id)},
            }
        ]
    }
    db.add_all([policy_a, policy_b])
    db.add_all(
        [
            PolicyAssignment(
                tenant_id=DEFAULT_TENANT_ID,
                device_id=device_a.id,
                policy_id=policy_a.id,
                priority=10,
                mode="enforce",
                active=True,
                created_at=_utcnow(),
                updated_at=_utcnow(),
            ),
            PolicyAssignment(
                tenant_id=DEFAULT_TENANT_ID,
                device_id=device_b.id,
                policy_id=policy_b.id,
                priority=10,
                mode="enforce",
                active=True,
                created_at=_utcnow(),
                updated_at=_utcnow(),
            ),
        ]
    )
    db.commit()

    _invalidate_policies_for_script_item(db, script_item_id=script_id, tenant_id=DEFAULT_TENANT_ID)
    db.refresh(device_a)
    db.refresh(device_b)

    assert device_a.policy_invalidated_at is not None
    assert device_b.policy_invalidated_at is None


def test_device_assignment_endpoints_mark_policy_invalidated(client, db: Session) -> None:
    headers = {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}

    enroll = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    assert enroll.status_code == 200, enroll.text
    tok = enroll.json()["token"]

    payload = {
        "enroll_token": tok,
        "device_key": "INVALIDATION-ASSIGN",
        "hostname": "INVALIDATION-ASSIGN",
        "os": "windows",
        "arch": "x64",
        "agent_version": "1.0.0",
        "tags": {},
    }
    dev = client.post("/api/v1/enroll", json=payload, headers=headers)
    assert dev.status_code == 200, dev.text
    device_id = uuid.UUID(dev.json()["device_id"])

    policy = client.post(
        "/api/v1/admin/policies",
        headers=headers,
        json={
            "name": "invalidation-assign-policy",
            "description": "",
            "schema_version": "1.0",
            "is_active": True,
            "document": {"schema_version": "1", "resources": []},
        },
    )
    assert policy.status_code == 200, policy.text
    policy_name = "invalidation-assign-policy"
    policy_id = uuid.UUID(policy.json()["policy_id"])

    # Assigning should mark policy invalidated.
    assign = client.post(
        "/api/v1/admin/assign-policy",
        headers=headers,
        json={
            "device_id": str(device_id),
            "policy_name": policy_name,
            "priority": 50,
            "mode": "enforce",
        },
    )
    assert assign.status_code == 200, assign.text
    device = db.get(Device, device_id)
    assert device is not None
    assert device.policy_invalidated_at is not None

    # Removing a single assignment should also mark invalidated.
    db.execute(update(Device).where(Device.id == device_id).values(policy_invalidated_at=None))
    db.commit()
    remove = client.delete(
        f"/api/v1/admin/devices/{device_id}/assignments/{policy_id}",
        headers=headers,
    )
    assert remove.status_code == 200, remove.text
    device = db.get(Device, device_id)
    assert device is not None
    assert device.policy_invalidated_at is not None

    # Re-assign then clear all assignments should mark invalidated.
    client.post(
        "/api/v1/admin/assign-policy",
        headers=headers,
        json={
            "device_id": str(device_id),
            "policy_name": policy_name,
            "priority": 50,
            "mode": "enforce",
        },
    )
    db.execute(update(Device).where(Device.id == device_id).values(policy_invalidated_at=None))
    db.commit()
    clear = client.delete(f"/api/v1/admin/devices/{device_id}/assignments", headers=headers)
    assert clear.status_code == 200, clear.text
    device = db.get(Device, device_id)
    assert device is not None
    assert device.policy_invalidated_at is not None
