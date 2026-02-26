from __future__ import annotations

import uuid

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import DeviceGroup, Policy, PolicyAssignment
from sqlalchemy import select


def _mk_policy(db, name: str = "Onboarding Policy") -> Policy:
    row = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name=name,
        description="",
        schema_version="1.0",
        is_active=True,
        document={"resources": []},
    )
    db.add(row)
    db.flush()
    return row


def _mk_group(db, name: str = "Onboarding Group") -> DeviceGroup:
    row = DeviceGroup(
        tenant_id=DEFAULT_TENANT_ID,
        name=name,
        description="",
    )
    db.add(row)
    db.flush()
    return row


def test_onboarding_plan_create_list_apply(client, db, admin_headers):
    policy = _mk_policy(db)
    group = _mk_group(db)
    db.commit()

    created = client.post(
        "/api/v1/admin/onboarding/plans",
        headers=admin_headers,
        json={
            "name": "New endpoint onboarding",
            "description": "audit-first staged onboarding",
            "mode": "audit",
            "rollout_strategy": "canary",
            "policy_ids": [str(policy.id)],
            "target_group_ids": [str(group.id)],
            "canary_group_ids": [str(group.id)],
        },
    )
    assert created.status_code == 200, created.text
    created_body = created.json()["plan"]
    assert created_body["name"] == "New endpoint onboarding"
    assert created_body["mode"] == "audit"
    assert created_body["policy_ids"] == [str(policy.id)]

    listed = client.get("/api/v1/admin/onboarding/plans?limit=50&offset=0", headers=admin_headers)
    assert listed.status_code == 200, listed.text
    listed_body = listed.json()
    assert listed_body["total"] >= 1
    assert any(item["id"] == created_body["id"] for item in listed_body["items"])

    applied = client.post(
        f"/api/v1/admin/onboarding/plans/{created_body['id']}/assignments",
        headers=admin_headers,
        json={"priority": 80},
    )
    assert applied.status_code == 200, applied.text
    result = applied.json()
    assert result["assigned"] == 1
    assert result["assignment_mode"] == "audit"

    assignment = db.scalar(
        select(PolicyAssignment).where(
            PolicyAssignment.tenant_id == DEFAULT_TENANT_ID,
            PolicyAssignment.policy_id == policy.id,
            PolicyAssignment.group_id == group.id,
        )
    )
    assert assignment is not None


def test_onboarding_plan_rejects_invalid_uuid(client, admin_headers):
    response = client.post(
        "/api/v1/admin/onboarding/plans",
        headers=admin_headers,
        json={
            "name": "Broken",
            "policy_ids": [str(uuid.uuid4())],
            "target_group_ids": ["not-a-uuid"],
        },
    )
    assert response.status_code == 400
