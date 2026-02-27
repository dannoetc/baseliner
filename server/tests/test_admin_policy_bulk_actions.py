from __future__ import annotations

import uuid

from sqlalchemy import select

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import Policy


def _mk_policy(name: str, *, active: bool = True) -> Policy:
    return Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name=name,
        description=f"{name} desc",
        schema_version="1.0",
        document={"resources": []},
        is_active=active,
    )


def test_admin_policy_bulk_activate_deactivate(client, db):
    p1 = _mk_policy("bulk-activate-a", active=False)
    p2 = _mk_policy("bulk-activate-b", active=False)
    db.add_all([p1, p2])
    db.commit()

    deactivate = client.post(
        "/api/v1/admin/policies/bulk-action",
        json={"action": "deactivate", "policy_ids": [str(p1.id), str(p2.id)]},
    )
    assert deactivate.status_code == 200
    assert deactivate.json()["updated"] == 0

    activate = client.post(
        "/api/v1/admin/policies/bulk-action",
        json={"action": "activate", "policy_ids": [str(p1.id), str(p2.id)]},
    )
    assert activate.status_code == 200
    body = activate.json()
    assert body["matched"] == 2
    assert body["updated"] == 2
    assert body["not_found_ids"] == []

    db.expire_all()
    refreshed = list(db.scalars(select(Policy).where(Policy.id.in_([p1.id, p2.id]))).all())
    assert all(policy.is_active for policy in refreshed)


def test_admin_policy_bulk_delete_handles_missing_ids(client, db):
    p1 = _mk_policy("bulk-delete-a", active=True)
    p2 = _mk_policy("bulk-delete-b", active=False)
    db.add_all([p1, p2])
    db.commit()

    missing_id = str(uuid.uuid4())
    resp = client.post(
        "/api/v1/admin/policies/bulk-action",
        json={"action": "delete", "policy_ids": [str(p1.id), str(p2.id), missing_id]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["requested"] == 3
    assert body["matched"] == 2
    assert body["deleted"] == 2
    assert body["not_found_ids"] == [missing_id]

    assert db.scalar(select(Policy).where(Policy.id == p1.id)) is None
    assert db.scalar(select(Policy).where(Policy.id == p2.id)) is None


def test_admin_policy_delete_endpoint_removes_policy(client, db):
    policy = _mk_policy("single-delete", active=True)
    db.add(policy)
    db.commit()

    resp = client.delete(f"/api/v1/admin/policies/{policy.id}")
    assert resp.status_code == 204
    assert db.scalar(select(Policy).where(Policy.id == policy.id)) is None
