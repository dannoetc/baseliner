import uuid

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import DeviceGroupMembership

from .test_device_groups_and_policy_targets import _create_device


def _create_group_via_api(client, *, tenant_id=DEFAULT_TENANT_ID, name="bulk-group") -> uuid.UUID:
    resp = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/device-groups",
        json={"name": name, "description": None},
    )
    assert resp.status_code == 200
    return uuid.UUID(resp.json()["id"])


def test_membership_bulk_add_idempotent_and_rejects_cross_tenant(client, db):
    tenant_id = DEFAULT_TENANT_ID
    group_id = _create_group_via_api(client, tenant_id=tenant_id, name="bulk-members")

    dev_same = _create_device(db, key="DEV-SAME", tenant_id=tenant_id)
    dev_other = _create_device(db, key="DEV-OTHER", tenant_id=uuid.uuid4())
    db.commit()

    resp = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships",
        json={"device_ids": [str(dev_same.id), str(dev_same.id), str(dev_other.id)]},
    )
    assert resp.status_code == 404

    rows = db.query(DeviceGroupMembership).filter_by(group_id=group_id).all()
    assert rows == []

    resp = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships",
        json={"device_ids": [str(dev_same.id), str(dev_same.id)]},
    )
    assert resp.status_code == 201
    created = resp.json()
    assert len(created) == 1

    rows = db.query(DeviceGroupMembership).filter_by(group_id=group_id).all()
    assert len(rows) == 1
    assert rows[0].device_id == dev_same.id


def test_remove_membership_only_deletes_specified(client, db):
    tenant_id = DEFAULT_TENANT_ID
    group_id = _create_group_via_api(client, tenant_id=tenant_id, name="bulk-remove")

    dev_keep = _create_device(db, key="DEV-KEEP", tenant_id=tenant_id)
    dev_remove = _create_device(db, key="DEV-REMOVE", tenant_id=tenant_id)
    db.commit()

    resp = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships",
        json={"device_ids": [str(dev_keep.id), str(dev_remove.id)]},
    )
    assert resp.status_code == 201
    created = resp.json()
    assert len(created) == 2

    resp = client.delete(
        f"/api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships/{dev_remove.id}"
    )
    assert resp.status_code == 204

    resp = client.get(f"/api/v1/admin/tenants/{tenant_id}/device-groups/{group_id}/memberships")
    assert resp.status_code == 200
    memberships = resp.json()
    assert len(memberships) == 1
    assert memberships[0]["device_id"] == str(dev_keep.id)
