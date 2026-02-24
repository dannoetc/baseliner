from __future__ import annotations

from datetime import timedelta

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    Device,
    Policy,
    RemediationPlaybook,
    RemediationPlaybookRun,
)


def _mk_device(db, key: str = "ops-device") -> Device:
    now = utcnow()
    row = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=key,
        hostname=key,
        os="windows",
        os_version="10.0",
        arch="x64",
        agent_version="0.3.0",
        auth_token_hash=f"hash-{key}",
        enrolled_at=now,
        last_seen_at=now,
    )
    db.add(row)
    db.flush()
    return row


def test_policy_operations_summary_includes_rule_and_recent_runs(client, db):
    now = utcnow()
    device = _mk_device(db, "ops-summary")
    policy = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="ops-summary-policy",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "notepad",
                    "name": "Notepad++",
                    "package_id": "Notepad++.Notepad++",
                }
            ]
        },
    )
    db.add(policy)
    db.flush()
    db.add(
        RemediationPlaybook(
            tenant_id=DEFAULT_TENANT_ID,
            resource_type="winget.package",
            resource_id="notepad",
            enabled=True,
            created_by="tester",
            fix_params_json={"mode": "safe"},
        )
    )
    db.add(
        RemediationPlaybookRun(
            tenant_id=DEFAULT_TENANT_ID,
            device_id=device.id,
            resource_type="winget.package",
            resource_id="notepad",
            status="failed",
            trigger_reason="heuristic_3x_24h",
            created_at=now - timedelta(hours=1),
            updated_at=now - timedelta(hours=1),
            terminal_reason="retry_exhausted",
            human_action_required=True,
            human_action_hint="Inspect host manually",
        )
    )
    db.commit()

    resp = client.get(f"/api/v1/admin/policies/{policy.id}/operations")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["policy_id"] == str(policy.id)
    assert body["resources"]
    first = body["resources"][0]
    assert first["resource_key"] == "winget.package:notepad"
    assert first["rule"] is not None
    assert first["failed_runs_24h"] >= 1
    assert first["latest_playbook"] is not None
    assert first["latest_playbook"]["human_action_required"] is True


def test_policy_operations_rule_upsert_create_and_update(client, db):
    policy = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="ops-upsert-policy",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "windows.service",
                    "id": "wuauserv",
                    "service_name": "wuauserv",
                }
            ]
        },
    )
    db.add(policy)
    db.commit()

    create_resp = client.put(
        f"/api/v1/admin/policies/{policy.id}/operations/resources/windows.service:wuauserv/rule",
        json={"enabled": True, "fix_params_json": {"restart": True}},
    )
    assert create_resp.status_code == 200, create_resp.text
    created = create_resp.json()
    assert created["enabled"] is True
    assert created["fix_params_json"]["restart"] is True

    update_resp = client.put(
        f"/api/v1/admin/policies/{policy.id}/operations/resources/windows.service:wuauserv/rule",
        json={"enabled": False, "fix_params_json": {"restart": False}},
    )
    assert update_resp.status_code == 200, update_resp.text
    updated = update_resp.json()
    assert updated["id"] == created["id"]
    assert updated["enabled"] is False
    assert updated["fix_params_json"]["restart"] is False
