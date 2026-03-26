from __future__ import annotations

import uuid

from baseliner_server.core.config import settings
from baseliner_server.core.integration_secrets import decrypt_secret_with_metadata
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    Device,
    DeviceCommand,
    DeviceGroup,
    DeviceGroupMembership,
    DeviceGroupMembershipMode,
    Policy,
    PolicyAssignment,
    PolicyGroupAssignment,
    SoftwareLibraryItem,
    TenantIntegrationConnection,
    TenantIntegrationFinding,
    TenantIntegrationInsight,
)
from baseliner_server.services.integration_providers import TicketCreateResult
from baseliner_server.services.integration_sync import enqueue_sync_job, process_pending_sync_jobs
from cryptography.fernet import Fernet
from sqlalchemy import select


def _create_tenant_and_key(client) -> tuple[str, str]:
    created = client.post("/api/v1/admin/tenants", json={"name": "integration-tenant"})
    assert created.status_code == 200, created.text
    tenant_id = created.json()["tenant"]["id"]

    issued = client.post(
        f"/api/v1/admin/tenants/{tenant_id}/admin-keys",
        json={"scope": "tenant_admin", "note": "integration-test"},
    )
    assert issued.status_code == 200, issued.text
    admin_key = issued.json()["admin_key"]
    return tenant_id, admin_key


def test_tenant_admin_lists_providers(client):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}

    resp = client.get("/api/v1/admin/integrations/providers", headers=headers)
    assert resp.status_code == 200, resp.text
    providers = {item["provider"] for item in resp.json()["items"]}
    assert {
        "microsoft365",
        "syncro",
        "defender",
        "halopsa",
        "openvas",
        "nodeware",
        "compliancescorecard",
    }.issubset(providers)


def test_tenant_admin_upserts_and_validates_connection(client):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}

    upsert = client.put(
        "/api/v1/admin/integrations/connections/syncro",
        headers=headers,
        json={
            "display_name": "Primary Syncro",
            "enabled": True,
            "config": {"subdomain": "acme"},
        },
    )
    assert upsert.status_code == 200, upsert.text
    body = upsert.json()["connection"]
    assert body["provider"] == "syncro"
    assert body["status"] == "pending"

    validate = client.get("/api/v1/admin/integrations/connections/syncro/validate", headers=headers)
    assert validate.status_code == 200, validate.text
    assert validate.json()["ok"] is False
    assert "api_key" in validate.json()["missing_fields"]


def test_tenant_admin_can_sync_after_secret_set(client, monkeypatch):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}

    monkeypatch.setattr(
        settings,
        "integration_secret_key",
        "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
    )
    monkeypatch.setattr(settings, "integration_secret_key_version", "test-v1")
    monkeypatch.setattr(settings, "integration_worker_stub_mode", True)

    upsert = client.put(
        "/api/v1/admin/integrations/connections/syncro",
        headers=headers,
        json={
            "enabled": True,
            "config": {"subdomain": "acme"},
            "secrets": {"api_key": "syncro-secret-token"},
        },
    )
    assert upsert.status_code == 200, upsert.text
    assert upsert.json()["connection"]["status"] == "connected"

    sync = client.post(
        "/api/v1/admin/integrations/connections/syncro/sync",
        headers=headers,
        json={"reason": "manual-test"},
    )
    assert sync.status_code == 200, sync.text
    body = sync.json()
    payload = body["connection"]
    assert body["job_id"]
    assert payload["last_sync_status"] == "ok"
    assert payload["status"] == "connected"
    assert "Synced" in str(payload["last_sync_message"])

    runs = client.get("/api/v1/admin/integrations/sync-runs", headers=headers)
    assert runs.status_code == 200, runs.text
    assert runs.json()["total"] == 1
    assert runs.json()["items"][0]["status"] == "completed"

    rerun = client.post(
        "/api/v1/admin/integrations/connections/syncro/sync",
        headers=headers,
        json={"reason": "duplicate"},
    )
    assert rerun.status_code == 200, rerun.text
    assert rerun.json()["job_id"]
    assert rerun.json()["job_id"] != body["job_id"]

    reruns = client.get("/api/v1/admin/integrations/sync-runs", headers=headers)
    assert reruns.status_code == 200, reruns.text
    assert reruns.json()["total"] == 2
    assert reruns.json()["items"][0]["status"] == "completed"


def test_microsoft365_connection_test_reports_encrypted_secret_decryption_failure(
    client, db, monkeypatch
):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    monkeypatch.setattr(settings, "integration_worker_stub_mode", False)
    monkeypatch.setattr(settings, "integration_secret_key", None)
    monkeypatch.setattr(settings, "oidc_secret_key", None)

    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="microsoft365",
        display_name="M365",
        enabled=True,
        status="connected",
        config={"tenant_id": "tenant-1", "client_id": "client-1"},
        secrets_enc={
            "client_secret": (
                "gAAAAABpnd3bFEhsxw1IfS4fVQnc6vVYmkU3ZmUb5B_tIZQg-Ywio6ZjB2OJy2ouo4faib_ED"
                "cc3GFxNdZDEpAYTMPCO-CaAx7CyML4l6YN5h4w5RElrbXjnZv18yWefFkukxFNa6Xjx"
            )
        },
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.commit()

    resp = client.post(
        "/api/v1/admin/integrations/connections/microsoft365/test",
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["ok"] is False
    assert "Restore INTEGRATION_SECRET_KEY" in payload["message"]


def test_trigger_sync_rejects_undecryptable_secret_before_queue(client, db, monkeypatch):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    monkeypatch.setattr(settings, "integration_worker_stub_mode", False)
    monkeypatch.setattr(settings, "integration_secret_key", None)
    monkeypatch.setattr(settings, "oidc_secret_key", None)

    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="microsoft365",
        display_name="M365",
        enabled=True,
        status="connected",
        config={"tenant_id": "tenant-1", "client_id": "client-1"},
        secrets_enc={
            "client_secret": (
                "gAAAAABpnd3bFEhsxw1IfS4fVQnc6vVYmkU3ZmUb5B_tIZQg-Ywio6ZjB2OJy2ouo4faib_ED"
                "cc3GFxNdZDEpAYTMPCO-CaAx7CyML4l6YN5h4w5RElrbXjnZv18yWefFkukxFNa6Xjx"
            )
        },
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.commit()

    resp = client.post(
        "/api/v1/admin/integrations/connections/microsoft365/sync",
        headers=headers,
        json={"reason": "secret-health-check"},
    )
    assert resp.status_code == 409, resp.text
    payload = resp.json()["detail"]
    assert payload["secret_health"] == "missing_key"
    assert "restore integration_secret_key" in payload["message"].lower()

    runs = client.get("/api/v1/admin/integrations/sync-runs?provider=microsoft365", headers=headers)
    assert runs.status_code == 200, runs.text
    assert runs.json()["total"] == 0


def test_connection_summary_and_health_expose_legacy_fallback_state(client, db, monkeypatch):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    legacy_key = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
    monkeypatch.setattr(settings, "integration_worker_stub_mode", False)
    monkeypatch.setattr(settings, "integration_secret_key", None)
    monkeypatch.setattr(settings, "oidc_secret_key", legacy_key)

    encrypted = Fernet(legacy_key.encode("utf-8")).encrypt(b"legacy-secret").decode("utf-8")
    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="microsoft365",
        display_name="M365",
        enabled=True,
        status="connected",
        config={"tenant_id": "tenant-1", "client_id": "client-1"},
        secrets_enc={"client_secret": encrypted},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.commit()

    listed = client.get("/api/v1/admin/integrations/connections", headers=headers)
    assert listed.status_code == 200, listed.text
    connection_row = listed.json()["items"][0]
    assert connection_row["secret_health"] == "legacy_fallback"
    assert connection_row["secret_key_source"] is None

    health = client.get(
        "/api/v1/admin/integrations/connections/microsoft365/health",
        headers=headers,
    )
    assert health.status_code == 200, health.text
    payload = health.json()
    assert payload["secret_health"] == "legacy_fallback"
    assert payload["healthy"] is False


def test_tenant_integration_worker_status_visible(client):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}

    status = client.get("/api/v1/admin/integrations/worker/status", headers=headers)
    assert status.status_code == 200, status.text
    payload = status.json()
    assert {"pending", "running", "stale_running"}.issubset(payload.keys())


def test_finding_remediation_assigns_policy(client, db):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    device = Device(
        tenant_id=tenant_uuid,
        device_key="DESKTOP-REMEDIATE",
        hostname="DESKTOP-REMEDIATE",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.3.3",
        auth_token_hash="hash",
        tags={},
        device_attributes={},
        enrolled_at=utcnow(),
    )
    policy = Policy(
        tenant_id=tenant_uuid,
        name="Integration Remediation Policy",
        description="test",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "id": "winget.package-notepadpp",
                    "type": "winget.package",
                    "package_id": "Notepad++.Notepad++",
                    "ensure": "present",
                }
            ]
        },
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    connection_id = uuid.uuid4()
    connection = TenantIntegrationConnection(
        id=connection_id,
        tenant_id=tenant_uuid,
        provider="microsoft365",
        display_name="M365",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    finding = TenantIntegrationFinding(
        tenant_id=tenant_uuid,
        connection_id=connection_id,
        provider="microsoft365",
        finding_key="test-finding-1",
        control_id="CM-6",
        title="Test finding",
        severity="high",
        status="open",
        asset_external_id="asset-1",
        evidence={},
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add_all([device, policy, connection])
    db.flush()
    db.add(finding)
    db.commit()

    suggested = client.get(
        f"/api/v1/admin/integrations/findings/{finding.id}/recommended-policies",
        headers=headers,
    )
    assert suggested.status_code == 200, suggested.text

    remediate = client.post(
        f"/api/v1/admin/integrations/findings/{finding.id}/remediate",
        headers=headers,
        json={"policy_id": str(policy.id), "mode": "enforce", "priority": 90},
    )
    assert remediate.status_code == 200, remediate.text
    body = remediate.json()
    assert body["assigned_count"] == 1
    assert body["targeted_device_count"] == 1


def test_create_integration_finding_ticket(client, db, monkeypatch):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="halopsa",
        display_name="HaloPSA",
        enabled=True,
        status="connected",
        config={"base_url": "https://halo.example.local"},
        secrets_enc={"api_key": "halo-api-key"},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.flush()
    finding = TenantIntegrationFinding(
        tenant_id=tenant_uuid,
        connection_id=connection.id,
        provider="microsoft365",
        finding_key="test-finding-ticket-1",
        control_id="CM-6",
        title="Ticketable finding",
        severity="high",
        status="open",
        asset_external_id="asset-123",
        evidence={},
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add(finding)
    db.commit()

    def _fake_create_provider_ticket(**kwargs):
        assert kwargs["provider"] == "halopsa"
        assert kwargs["finding_key"] == "test-finding-ticket-1"
        return TicketCreateResult(
            provider="halopsa",
            ticket_id="HALO-123",
            ticket_url="https://halo.example.local/tickets/HALO-123",
            status="created",
            raw={"id": "HALO-123"},
        )

    monkeypatch.setattr(
        "baseliner_server.api.v1.admin.integrations.create_provider_ticket",
        _fake_create_provider_ticket,
    )

    response = client.post(
        f"/api/v1/admin/integrations/findings/{finding.id}/ticket",
        headers=headers,
        json={"provider": "halopsa", "severity": "high"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "halopsa"
    assert body["ticket_id"] == "HALO-123"

    db.expire_all()
    persisted = db.get(TenantIntegrationFinding, finding.id)
    assert persisted is not None
    assert persisted.status == "in_progress"
    assert persisted.evidence["last_ticket"]["ticket_id"] == "HALO-123"
    assert persisted.evidence["last_ticket"]["provider"] == "halopsa"


def test_integration_directory_groups_and_memberships(client, db):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    connection_id = uuid.uuid4()
    connection = TenantIntegrationConnection(
        id=connection_id,
        tenant_id=tenant_uuid,
        provider="microsoft365",
        display_name="M365",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    device = Device(
        tenant_id=tenant_uuid,
        device_key="DESKTOP-GROUPSYNC",
        hostname="DESKTOP-GROUPSYNC",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.3.3",
        auth_token_hash="hash",
        tags={},
        device_attributes={},
        enrolled_at=utcnow(),
    )
    group = DeviceGroup(
        tenant_id=tenant_uuid,
        name="Entra Security Group",
        description="Synced from Entra",
        membership_mode=DeviceGroupMembershipMode.static,
        expression_version=1,
        active=True,
        integration_managed=True,
        integration_provider="microsoft365",
        integration_external_id="entra-group-123",
        integration_metadata={
            "unmatched_sample": [
                {
                    "member_external_id": "member-unmatched-1",
                    "member_display_name": "Unmatched Host",
                    "match_strategy": "none",
                }
            ]
        },
        integration_last_synced_at=utcnow(),
    )
    policy = Policy(
        tenant_id=tenant_uuid,
        name="Linked policy",
        description="test",
        schema_version="1.0",
        is_active=True,
        document={"resources": []},
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add_all([connection, device, group, policy])
    db.flush()
    db.add(
        DeviceGroupMembership(
            tenant_id=tenant_uuid,
            group_id=group.id,
            device_id=device.id,
            matched=True,
            matched_at=utcnow(),
            reason={
                "member_external_id": "member-1",
                "member_display_name": "DESKTOP-GROUPSYNC",
                "match_strategy": "hostname",
            },
            group_expression_version=group.expression_version,
        )
    )
    db.add(
        PolicyGroupAssignment(
            tenant_id=tenant_uuid,
            policy_id=policy.id,
            group_id=group.id,
            mode="enforce",
            priority=100,
            active=True,
        )
    )
    db.commit()

    groups_resp = client.get("/api/v1/admin/integrations/groups", headers=headers)
    assert groups_resp.status_code == 200, groups_resp.text
    payload = groups_resp.json()
    assert payload["total"] == 1
    item = payload["items"][0]
    assert item["group_id"] == str(group.id)
    assert item["synced_member_count"] == 1
    assert item["unmatched_member_count"] == 0
    assert item["assigned_policies"] == 1

    members_resp = client.get(
        f"/api/v1/admin/integrations/groups/{group.id}/memberships",
        headers=headers,
    )
    assert members_resp.status_code == 200, members_resp.text
    members = members_resp.json()["items"]
    assert len(members) == 2
    assert any(
        member["matched"] is True and member["hostname"] == "DESKTOP-GROUPSYNC"
        for member in members
    )
    assert any(
        member["matched"] is False and member["member_external_id"] == "member-unmatched-1"
        for member in members
    )


def test_defender_sync_creates_actionable_software_insight(client, db, monkeypatch):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    monkeypatch.setattr(settings, "integration_worker_stub_mode", True)

    device_one = Device(
        tenant_id=tenant_uuid,
        device_key="DBCHECK-WS-01",
        hostname="DBCHECK-WS-01",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.3.3",
        auth_token_hash="hash",
        tags={},
        device_attributes={"aad_device_id": "aad-device-1"},
        enrolled_at=utcnow(),
    )
    device_two = Device(
        tenant_id=tenant_uuid,
        device_key="DBCHECK-WS-02",
        hostname="DBCHECK-WS-02",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.3.3",
        auth_token_hash="hash",
        tags={},
        device_attributes={"aad_device_id": "aad-device-2"},
        enrolled_at=utcnow(),
    )
    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="defender",
        display_name="Defender",
        enabled=True,
        status="connected",
        config={"tenant_id": "tenant-1", "client_id": "client-1"},
        secrets_enc={"client_secret": "secret-1"},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add_all([device_one, device_two, connection])
    db.flush()
    enqueue_sync_job(
        db,
        tenant_id=tenant_uuid,
        connection=connection,
        sync_type="full",
        trigger="manual",
        reason="defender-test",
        requested_by="test",
    )
    processed = process_pending_sync_jobs(db, max_jobs=1, lease_owner="test-worker")
    assert processed == 1

    insights_resp = client.get(
        "/api/v1/admin/integrations/insights?provider=defender",
        headers=headers,
    )
    assert insights_resp.status_code == 200, insights_resp.text
    payload = insights_resp.json()
    assert payload["total"] == 1
    insight = payload["items"][0]
    assert insight["software_name"] == "Google Chrome"
    assert insight["recommended_action_payload"]["package_id"] == "Google.Chrome"
    assert insight["affected_asset_count"] == 2
    assert insight["affected_finding_count"] == 2


def test_microsoft365_sync_reports_encrypted_secret_decryption_failure(db, monkeypatch):
    tenant_uuid = uuid.uuid4()

    monkeypatch.setattr(settings, "integration_worker_stub_mode", False)
    monkeypatch.setattr(settings, "integration_secret_key", None)
    monkeypatch.setattr(settings, "oidc_secret_key", None)

    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="microsoft365",
        display_name="M365",
        enabled=True,
        status="connected",
        config={"tenant_id": "tenant-1", "client_id": "client-1"},
        secrets_enc={
            "client_secret": (
                "gAAAAABpnd3bFEhsxw1IfS4fVQnc6vVYmkU3ZmUb5B_tIZQg-Ywio6ZjB2OJy2ouo4faib_ED"
                "cc3GFxNdZDEpAYTMPCO-CaAx7CyML4l6YN5h4w5RElrbXjnZv18yWefFkukxFNa6Xjx"
            )
        },
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.flush()

    job, created = enqueue_sync_job(
        db,
        tenant_id=tenant_uuid,
        connection=connection,
        sync_type="full",
        trigger="manual",
        reason="decryption-failure-test",
        requested_by="test",
    )
    assert created is True

    processed = process_pending_sync_jobs(db, max_jobs=1, lease_owner="test-worker")
    assert processed == 1

    db.refresh(job)
    db.refresh(connection)
    assert job.status == "failed"
    assert "Restore INTEGRATION_SECRET_KEY" in str(job.error_summary or "")
    assert connection.last_sync_status == "error"
    assert "Restore INTEGRATION_SECRET_KEY" in str(connection.last_sync_message or "")


def test_rotate_integration_secrets_reencrypts_under_primary_key(client, db, monkeypatch):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    legacy_key = Fernet.generate_key().decode("utf-8")
    primary_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setattr(settings, "integration_worker_stub_mode", False)
    monkeypatch.setattr(settings, "oidc_secret_key", legacy_key)
    monkeypatch.setattr(settings, "integration_secret_key", primary_key)
    monkeypatch.setattr(settings, "integration_secret_key_version", "rotate-v2")

    encrypted = Fernet(legacy_key.encode("utf-8")).encrypt(b"legacy-secret").decode("utf-8")
    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="microsoft365",
        display_name="M365",
        enabled=True,
        status="connected",
        config={"tenant_id": "tenant-1", "client_id": "client-1"},
        secrets_enc={"client_secret": encrypted},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.commit()

    resp = client.post(
        "/api/v1/admin/integrations/connections/microsoft365/rotate-secrets",
        headers=headers,
        json={"reason": "rotate-to-primary"},
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["rotated_secret_count"] == 1
    assert payload["connection"]["secret_key_source"] == "integration_secret_key"
    assert payload["connection"]["secret_key_version"] == "rotate-v2"
    assert payload["connection"]["last_secret_saved_by"]

    db.refresh(connection)
    assert connection.secrets_enc["client_secret"] != encrypted
    decrypted = decrypt_secret_with_metadata(connection.secrets_enc["client_secret"])
    assert decrypted.key_source == "integration_secret_key"
    assert decrypted.key_version == "rotate-v2"
    assert decrypted.plaintext == "legacy-secret"


def test_defender_insight_recommended_policies_and_remediation(client, db):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    device_one = Device(
        tenant_id=tenant_uuid,
        device_key="DBCHECK-WS-01",
        hostname="DBCHECK-WS-01",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.3.3",
        auth_token_hash="hash",
        tags={},
        device_attributes={},
        enrolled_at=utcnow(),
    )
    device_two = Device(
        tenant_id=tenant_uuid,
        device_key="DBCHECK-WS-02",
        hostname="DBCHECK-WS-02",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="0.3.3",
        auth_token_hash="hash",
        tags={},
        device_attributes={},
        enrolled_at=utcnow(),
    )
    policy = Policy(
        tenant_id=tenant_uuid,
        name="Chrome Patch Policy",
        description="Ensure Chrome present",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "id": "winget.package-google-chrome",
                    "type": "winget.package",
                    "package_id": "Google.Chrome",
                    "ensure": "present",
                }
            ]
        },
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="defender",
        display_name="Defender",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add_all([device_one, device_two, policy, connection])
    db.flush()
    finding = TenantIntegrationFinding(
        tenant_id=tenant_uuid,
        connection_id=connection.id,
        provider="defender",
        finding_key="defender-finding-1",
        control_id="DEFENDER-SOFTWARE-UPDATE",
        title="Google Chrome requires update",
        severity="high",
        status="open",
        asset_external_id="defender-machine-1",
        evidence={
            "matched_device_id": str(device_one.id),
            "recommended_package_id": "Google.Chrome",
        },
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add_all([device_one, device_two, policy, connection])
    db.flush()

    insight = TenantIntegrationInsight(
        tenant_id=tenant_uuid,
        connection_id=connection.id,
        provider="defender",
        insight_key="defender:software-update:google:google chrome:133",
        category="software_update",
        title="Google Chrome requires update on 2 devices",
        summary="Chrome is outdated.",
        severity="high",
        priority_score=90,
        status="open",
        affected_asset_count=2,
        affected_finding_count=1,
        software_vendor="Google",
        software_name="Google Chrome",
        software_version="132.0.6834.84",
        recommended_version="133.0.6943.127",
        recommended_action_type="assign_policy",
        recommended_action_payload={
            "package_id": "Google.Chrome",
            "resource_type": "winget.package",
        },
        evidence={
            "finding_ids": [],
            "matched_device_ids": [str(device_one.id), str(device_two.id)],
        },
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add_all([finding, insight])
    db.commit()

    recommended = client.get(
        f"/api/v1/admin/integrations/insights/{insight.id}/recommended-policies",
        headers=headers,
    )
    assert recommended.status_code == 200, recommended.text
    recommended_items = recommended.json()["items"]
    assert recommended_items[0]["policy_id"] == str(policy.id)

    remediation = client.post(
        f"/api/v1/admin/integrations/insights/{insight.id}/remediate",
        headers=headers,
        json={"policy_id": str(policy.id), "mode": "enforce", "priority": 80},
    )
    assert remediation.status_code == 200, remediation.text
    body = remediation.json()
    assert body["targeted_device_count"] == 2
    assert body["assigned_count"] == 2

    db.expire_all()
    persisted = db.get(TenantIntegrationInsight, insight.id)
    assert persisted is not None
    assert persisted.status == "remediating"
    followup_commands = db.scalars(
        select(DeviceCommand).where(DeviceCommand.tenant_id == tenant_uuid)
    ).all()
    assert len(followup_commands) == 2
    assert all(
        getattr(command.type, "value", str(command.type)) == "force_full_sweep"
        for command in followup_commands
    )


def test_defender_insight_recommended_policies_include_executable_software_library_policy(
    client, db
):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="defender",
        display_name="Defender",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    library_item = SoftwareLibraryItem(
        tenant_id=tenant_uuid,
        scope="tenant",
        name="Google Chrome Latest",
        publisher="Google",
        source_type="winget",
        winget_id="Google.Chrome",
        active=True,
        created_by_actor_type="admin",
        created_by_actor_id="test",
    )
    db.add_all([connection, library_item])
    db.flush()
    policy = Policy(
        tenant_id=tenant_uuid,
        name="Chrome Latest via Library",
        description="test",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "software.library_item",
                    "id": str(library_item.id),
                    "ensure": "present",
                }
            ]
        },
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    insight = TenantIntegrationInsight(
        tenant_id=tenant_uuid,
        connection_id=connection.id,
        provider="defender",
        insight_key="defender:software-update:google:chrome:library",
        category="software_update",
        title="Google Chrome requires update on 1 device",
        summary="Chrome is outdated.",
        severity="high",
        priority_score=90,
        status="open",
        affected_asset_count=1,
        affected_finding_count=0,
        software_vendor="Google",
        software_name="Google Chrome",
        software_version="132.0.0",
        recommended_version="133.0.0",
        recommended_action_type="assign_policy",
        recommended_action_payload={"package_id": "Google.Chrome"},
        evidence={"finding_ids": []},
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add_all([policy, insight])
    db.commit()

    recommended = client.get(
        f"/api/v1/admin/integrations/insights/{insight.id}/recommended-policies",
        headers=headers,
    )
    assert recommended.status_code == 200, recommended.text
    body = recommended.json()["items"]
    assert body[0]["policy_id"] == str(policy.id)
    assert body[0]["executable"] is True
    assert "latest-version semantics" in body[0]["rationale"]


def test_defender_insight_accept_and_dismiss(client, db):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="defender",
        display_name="Defender",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.flush()
    insight = TenantIntegrationInsight(
        tenant_id=tenant_uuid,
        connection_id=connection.id,
        provider="defender",
        insight_key="defender:software-update:test",
        category="software_update",
        title="Google Chrome requires update on 1 device",
        summary="Chrome is outdated.",
        severity="high",
        priority_score=80,
        status="open",
        affected_asset_count=1,
        affected_finding_count=1,
        software_vendor="Google",
        software_name="Google Chrome",
        software_version="132",
        recommended_version="133",
        recommended_action_type="assign_policy",
        recommended_action_payload={"package_id": "Google.Chrome"},
        evidence={},
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add(insight)
    db.commit()

    accept_resp = client.post(
        f"/api/v1/admin/integrations/insights/{insight.id}/accept",
        headers=headers,
        json={},
    )
    assert accept_resp.status_code == 200, accept_resp.text
    assert accept_resp.json()["status"] == "accepted"

    dismiss_resp = client.post(
        f"/api/v1/admin/integrations/insights/{insight.id}/dismiss",
        headers=headers,
        json={},
    )
    assert dismiss_resp.status_code == 200, dismiss_resp.text
    assert dismiss_resp.json()["status"] == "dismissed"


def test_defender_insight_recommended_policies_do_not_fallback_to_recent_active_policy(client, db):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="defender",
        display_name="Defender",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    unrelated_policy = Policy(
        tenant_id=tenant_uuid,
        name="Firefox Stable Update Ring",
        description="test",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "mozilla.firefox",
                    "package_id": "Mozilla.Firefox",
                }
            ]
        },
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add_all([connection, unrelated_policy])
    db.flush()

    insight = TenantIntegrationInsight(
        tenant_id=tenant_uuid,
        connection_id=connection.id,
        provider="defender",
        insight_key="defender:software-update:cisco:webex:44",
        category="software_update",
        title="Cisco Webex requires update on 1 device",
        summary="Webex is behind the recommended version.",
        severity="high",
        priority_score=88,
        status="open",
        affected_asset_count=1,
        affected_finding_count=1,
        software_vendor="Cisco",
        software_name="Cisco Webex",
        software_version="44.1.0",
        recommended_version="44.2.0",
        recommended_action_type="assign_policy",
        recommended_action_payload={
            "resource_type": "winget.package",
            "package_id": "Cisco.Webex",
        },
        evidence={"finding_ids": []},
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add(insight)
    db.commit()

    recommended = client.get(
        f"/api/v1/admin/integrations/insights/{insight.id}/recommended-policies",
        headers=headers,
    )
    assert recommended.status_code == 200, recommended.text
    assert recommended.json()["items"] == []


def test_defender_insight_remediation_requires_matched_or_explicit_target_devices(client, db):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    first_device = Device(
        tenant_id=tenant_uuid,
        hostname="host-one",
        device_key="host-one",
        auth_token_hash="hash-one",
        status="active",
    )
    second_device = Device(
        tenant_id=tenant_uuid,
        hostname="host-two",
        device_key="host-two",
        auth_token_hash="hash-two",
        status="active",
    )
    policy = Policy(
        tenant_id=tenant_uuid,
        name="Webex Update Ring",
        description="test",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "cisco.webex",
                    "package_id": "Cisco.Webex",
                }
            ]
        },
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="defender",
        display_name="Defender",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add_all([first_device, second_device, policy, connection])
    db.flush()

    insight = TenantIntegrationInsight(
        tenant_id=tenant_uuid,
        connection_id=connection.id,
        provider="defender",
        insight_key="defender:software-update:cisco:webex:empty-targets",
        category="software_update",
        title="Cisco Webex requires update on 0 matched devices",
        summary="Matched device evidence is missing.",
        severity="high",
        priority_score=88,
        status="open",
        affected_asset_count=2,
        affected_finding_count=0,
        software_vendor="Cisco",
        software_name="Cisco Webex",
        software_version="44.1.0",
        recommended_version="44.2.0",
        recommended_action_type="assign_policy",
        recommended_action_payload={
            "resource_type": "winget.package",
            "package_id": "Cisco.Webex",
        },
        evidence={"finding_ids": [], "matched_device_ids": []},
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add(insight)
    db.commit()

    remediation = client.post(
        f"/api/v1/admin/integrations/insights/{insight.id}/remediate",
        headers=headers,
        json={"policy_id": str(policy.id), "mode": "enforce", "priority": 80},
    )
    assert remediation.status_code == 400, remediation.text
    assert (
        remediation.json()["detail"]
        == "Insight has no matched devices; select target devices explicitly."
    )

    assignments = db.scalars(
        select(PolicyAssignment).where(
            PolicyAssignment.tenant_id == tenant_uuid,
            PolicyAssignment.policy_id == policy.id,
        )
    ).all()
    assert assignments == []


def test_non_policy_integration_insights_do_not_emit_policy_recommendations(client, db):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="microsoft365",
        display_name="Microsoft 365",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    unrelated_policy = Policy(
        tenant_id=tenant_uuid,
        name="Firefox Stable Update Ring",
        description="test",
        schema_version="1.0",
        is_active=True,
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "mozilla.firefox",
                    "package_id": "Mozilla.Firefox",
                }
            ]
        },
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add_all([connection, unrelated_policy])
    db.flush()

    insight = TenantIntegrationInsight(
        tenant_id=tenant_uuid,
        connection_id=connection.id,
        provider="microsoft365",
        insight_key="microsoft365:intune-update-rings:missing",
        category="software_update",
        title="No Intune Windows Update for Business configuration observed",
        summary="The Microsoft 365 sync did not observe any Windows Update for Business configurations in Intune.",
        severity="medium",
        priority_score=40,
        status="open",
        affected_asset_count=0,
        affected_finding_count=0,
        recommended_action_type="review_intune_update_rings",
        recommended_action_payload={"provider": "microsoft365"},
        evidence={"windows_update_ring_count": 0},
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add(insight)
    db.commit()

    recommended = client.get(
        f"/api/v1/admin/integrations/insights/{insight.id}/recommended-policies",
        headers=headers,
    )
    assert recommended.status_code == 200, recommended.text
    assert recommended.json()["items"] == []


def test_defender_insights_include_affected_assets(client, db):
    tenant_id, admin_key = _create_tenant_and_key(client)
    headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}
    tenant_uuid = uuid.UUID(tenant_id)

    connection = TenantIntegrationConnection(
        tenant_id=tenant_uuid,
        provider="defender",
        display_name="Defender",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.flush()
    insight = TenantIntegrationInsight(
        tenant_id=tenant_uuid,
        connection_id=connection.id,
        provider="defender",
        insight_key="defender:software-update:chrome",
        category="software_update",
        title="Google Chrome requires update on 2 devices",
        summary="Chrome is outdated.",
        severity="high",
        priority_score=80,
        status="open",
        affected_asset_count=2,
        affected_finding_count=2,
        software_vendor="Google",
        software_name="Google Chrome",
        software_version="134.0.0",
        recommended_version="135.0.1",
        recommended_action_type="assign_policy",
        recommended_action_payload={"package_id": "Google.Chrome"},
        evidence={
            "sample_assets": [
                {
                    "device_id": "device-1",
                    "asset_external_id": "defender-machine-1",
                    "display_name": "DBCHECK-LT-01",
                }
            ],
            "matched_device_ids": ["device-1", "device-2"],
            "sample_machine_names": ["DBCHECK-LT-01", "DBCHECK-LT-02"],
        },
        first_seen_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add(insight)
    db.commit()

    listed = client.get("/api/v1/admin/integrations/insights", headers=headers)
    assert listed.status_code == 200, listed.text
    payload = listed.json()["items"][0]
    assert payload["affected_assets"] == [
        {
            "device_id": "device-1",
            "asset_external_id": "defender-machine-1",
            "display_name": "DBCHECK-LT-01",
        },
        {
            "device_id": "device-2",
            "asset_external_id": None,
            "display_name": "DBCHECK-LT-02",
        },
    ]
