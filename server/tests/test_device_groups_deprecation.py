from datetime import datetime, timezone

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Device


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _create_device(db, *, key: str, tenant_id=DEFAULT_TENANT_ID) -> Device:
    device = Device(
        tenant_id=tenant_id,
        device_key=key,
        hostname=f"host-{key}",
        os="windows",
        os_version="10.0",
        arch="x64",
        agent_version="0.1.0",
        tags={},
        enrolled_at=_utcnow(),
        last_seen_at=_utcnow(),
        auth_token_hash="test",
    )
    db.add(device)
    db.flush()
    return device


def test_device_group_members_endpoints_are_deprecated(client, db):
    tenant_id = DEFAULT_TENANT_ID

    group_resp = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups",
        json={"name": "deprecated", "description": "legacy members endpoint"},
    )
    assert group_resp.status_code == 200
    group_id = group_resp.json()["id"]

    device = _create_device(db, key="DEPRECATION-DEVICE")
    db.commit()

    add_resp = client.post(
        f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/members",
        json={"device_ids": [str(device.id)]},
    )
    assert add_resp.status_code == 200
    assert add_resp.headers.get("Deprecation") == "true"
    assert "Use /memberships endpoints instead" in add_resp.headers.get(
        "Deprecation-Reason", ""
    )
    assert add_resp.headers.get("Sunset")
    assert str(device.id) in add_resp.json()["members"]

    list_resp = client.get(f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/members")
    assert list_resp.status_code == 200
    assert list_resp.headers.get("Deprecation") == "true"
    assert "Use /memberships endpoints instead" in list_resp.headers.get(
        "Deprecation-Reason", ""
    )
    assert list_resp.headers.get("Sunset")
    assert list_resp.json()["members"] == [str(device.id)]

    delete_resp = client.delete(
        f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/members/{device.id}"
    )
    assert delete_resp.status_code == 200
    assert delete_resp.headers.get("Deprecation") == "true"
    assert "Use /memberships endpoints instead" in delete_resp.headers.get(
        "Deprecation-Reason", ""
    )
    assert delete_resp.headers.get("Sunset")
    assert delete_resp.json()["members"] == []
