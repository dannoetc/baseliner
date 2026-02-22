from __future__ import annotations

from datetime import datetime, timezone

from baseliner_server.api.deps import hash_token
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Device, DeviceGroup, DeviceGroupMembership, Policy


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _create_device(
    db,
    *,
    key: str,
    agent_version: str = "0.3.2",
    supported_resource_types: list[str] | None = None,
) -> Device:
    attrs: dict[str, object] = {}
    if supported_resource_types is not None:
        attrs["supported_resource_types"] = supported_resource_types
    device = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=key,
        hostname=f"host-{key}",
        os="windows",
        os_version="10.0",
        arch="x64",
        agent_version=agent_version,
        tags={},
        device_attributes=attrs,
        enrolled_at=_utcnow(),
        last_seen_at=_utcnow(),
        auth_token_hash=hash_token(f"tok-{key}"),
    )
    db.add(device)
    db.flush()
    return device


def _create_policy_with_user_right(db, *, name: str) -> Policy:
    policy = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name=name,
        description="",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "windows.user_rights_assignment",
                    "id": "deny-rdp-guest",
                    "right_name": "SeDenyRemoteInteractiveLogonRight",
                    "principals": ["Guest"],
                    "ensure": "present",
                }
            ]
        },
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(policy)
    db.flush()
    return policy


def test_assign_policy_rejects_unsupported_resource_types(client, db):
    device = _create_device(db, key="CAP-REJECT", agent_version="0.3.2")
    policy = _create_policy_with_user_right(db, name="capability-reject-policy")
    db.commit()

    resp = client.post(
        "/api/v1/admin/assign-policy",
        json={
            "device_id": str(device.id),
            "policy_name": policy.name,
            "priority": 50,
            "mode": "enforce",
        },
    )
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["device_id"] == str(device.id)
    assert detail["policy_id"] == str(policy.id)
    assert "windows.user_rights_assignment" in detail["unsupported_resource_types"]


def test_assign_policy_allows_device_reporting_capability(client, db):
    device = _create_device(
        db,
        key="CAP-ALLOW",
        agent_version="0.3.2",
        supported_resource_types=[
            "winget.package",
            "script.powershell",
            "windows.user_rights_assignment",
        ],
    )
    policy = _create_policy_with_user_right(db, name="capability-allow-policy")
    db.commit()

    resp = client.post(
        "/api/v1/admin/assign-policy",
        json={
            "device_id": str(device.id),
            "policy_name": policy.name,
            "priority": 50,
            "mode": "enforce",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_group_assignment_rejects_when_any_member_lacks_capability(client, db):
    device = _create_device(db, key="GROUP-CAP-REJECT", agent_version="0.3.2")
    policy = _create_policy_with_user_right(db, name="capability-group-policy")
    group = DeviceGroup(
        tenant_id=DEFAULT_TENANT_ID,
        name="capability-group",
        description=None,
        created_at=_utcnow(),
        updated_at=_utcnow(),
    )
    db.add(group)
    db.flush()
    db.add(
        DeviceGroupMembership(
            tenant_id=DEFAULT_TENANT_ID,
            group_id=group.id,
            device_id=device.id,
            matched=True,
            created_at=_utcnow(),
        )
    )
    db.commit()

    resp = client.put(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/device-groups/{group.id}/assignments/{policy.id}",
        json={"priority": 50, "mode": "enforce"},
    )
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["group_id"] == str(group.id)
    assert detail["unsupported_device_count"] >= 1
    first = detail["unsupported_devices"][0]
    assert first["device_id"] == str(device.id)
    assert "windows.user_rights_assignment" in first["unsupported_resource_types"]
