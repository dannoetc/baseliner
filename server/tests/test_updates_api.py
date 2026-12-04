from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from baseliner_server.api.deps import hash_token
from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.core.time import utcnow
from baseliner_server.db.models import (
    AutomationSchedule,
    Device,
    DeviceCommand,
    DeviceCommandStatus,
    DeviceCommandType,
    DeviceUpdateOffer,
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    SoftwareSourceType,
    TenantIntegrationConnection,
    TenantIntegrationInsight,
    UpdateApproval,
)
from baseliner_server.services.integration_sync import enqueue_sync_job, process_pending_sync_jobs
from baseliner_server.services.remediation_automation import process_due_automation_schedules
from baseliner_server.services.updates import compute_offer_freshness
from sqlalchemy import select


def _create_device(db, *, token: str = "update-token") -> Device:
    row = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key=f"device-{uuid.uuid4().hex[:8]}",
        hostname="windows-host",
        os="windows",
        os_version="11",
        arch="x64",
        agent_version="1.0.0",
        auth_token_hash=hash_token(token),
        tags={},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_update_approvals_and_manual_queue(client, db, admin_headers):
    device = _create_device(db)

    approval = client.put(
        "/api/v1/admin/updates/approvals",
        headers=admin_headers,
        json={
            "scope_type": "tenant",
            "status": "approved",
            "sources": ["winget", "windows_update"],
            "windows_classifications": ["security", "quality"],
            "reason": "maintenance-window-approved",
        },
    )
    assert approval.status_code == 200, approval.text
    assert approval.json()["status"] == "approved"

    summary = client.get("/api/v1/admin/updates/summary", headers=admin_headers)
    assert summary.status_code == 200, summary.text
    assert summary.json()["approved_scopes"] == 1

    scan = client.post("/api/v1/admin/updates/scan", headers=admin_headers, json={})
    assert scan.status_code == 200, scan.text
    assert scan.json()["queued_count"] == 1
    assert scan.json()["device_ids"] == [str(device.id)]

    install = client.post("/api/v1/admin/updates/install", headers=admin_headers, json={})
    assert install.status_code == 200, install.text
    assert install.json()["queued_count"] == 1

    rows = list(
        db.scalars(
            select(DeviceCommand)
            .where(DeviceCommand.device_id == device.id)
            .order_by(DeviceCommand.created_at.asc())
        ).all()
    )
    assert [row.payload.get("op") for row in rows] == ["update_scan", "update_install"]

    history = client.get("/api/v1/admin/updates/history", headers=admin_headers)
    assert history.status_code == 200, history.text
    assert len(history.json()) == 2
    assert {row["lifecycle_state"] for row in history.json()} == {"queued"}


def test_manual_update_queue_skips_unsupported_agent(client, db, admin_headers):
    device = _create_device(db)
    device.agent_version = "0.18.2"
    db.add(device)
    db.commit()

    scan = client.post("/api/v1/admin/updates/scan", headers=admin_headers, json={})
    assert scan.status_code == 200, scan.text
    assert scan.json()["queued_count"] == 0
    assert scan.json()["device_ids"] == []

    rows = list(db.scalars(select(DeviceCommand).where(DeviceCommand.device_id == device.id)).all())
    assert rows == []


def test_manual_update_queue_deduplicates_active_command(client, db, admin_headers):
    device = _create_device(db)
    existing = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.one_off,
        payload={"source": "updates", "op": "update_scan", "trigger": "manual_api"},
        status=DeviceCommandStatus.pending,
        created_at=utcnow(),
    )
    db.add(existing)
    db.commit()

    scan = client.post("/api/v1/admin/updates/scan", headers=admin_headers, json={})
    assert scan.status_code == 200, scan.text
    assert scan.json()["queued_count"] == 0

    rows = list(db.scalars(select(DeviceCommand).where(DeviceCommand.device_id == device.id)).all())
    assert len(rows) == 1
    assert rows[0].id == existing.id


def test_manual_update_queue_deduplicates_scan_even_when_newer_install_is_pending(
    client, db, admin_headers
):
    device = _create_device(db)
    existing_scan = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.one_off,
        payload={"source": "updates", "op": "update_scan", "trigger": "automation_schedule"},
        status=DeviceCommandStatus.pending,
        created_at=utcnow() - timedelta(minutes=5),
    )
    newer_install = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.one_off,
        payload={"source": "updates", "op": "update_install", "trigger": "manual_api"},
        status=DeviceCommandStatus.pending,
        created_at=utcnow(),
    )
    db.add_all([existing_scan, newer_install])
    db.commit()

    scan = client.post("/api/v1/admin/updates/scan", headers=admin_headers, json={})
    assert scan.status_code == 200, scan.text
    assert scan.json()["queued_count"] == 0

    rows = list(
        db.scalars(
            select(DeviceCommand)
            .where(DeviceCommand.device_id == device.id)
            .order_by(DeviceCommand.created_at.asc())
        ).all()
    )
    assert [row.id for row in rows] == [existing_scan.id, newer_install.id]
    assert [row.payload.get("op") for row in rows] == ["update_scan", "update_install"]


def test_complete_update_scan_persists_offers(client, db, admin_headers):
    token = "device-update-complete"
    device = _create_device(db, token=token)
    command = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.one_off,
        payload={"source": "updates", "op": "update_scan", "trigger": "manual_api"},
        status=DeviceCommandStatus.leased,
        leased_by_device_id=device.id,
        leased_at=datetime.now(timezone.utc),
        lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        created_at=datetime.now(timezone.utc),
    )
    db.add(command)
    db.commit()

    output = {
        "counts": {"available": 1, "installed": 0, "failed": 0, "remaining": 1},
        "offers_by_source": {
            "winget": [
                {
                    "update_key": "Notepad++.Notepad++",
                    "title": "Notepad++",
                    "classification": "software",
                    "kb_ids": [],
                    "current_version": "8.6.0",
                    "available_version": "8.6.4",
                    "reboot_required": False,
                    "status": "available",
                    "raw": {"source": "winget"},
                }
            ],
            "windows_update": [],
        },
    }

    completed = client.post(
        f"/api/v1/device/commands/{command.id}/complete",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "status": "succeeded",
            "output": json.dumps(output),
            "started_at": utcnow().isoformat(),
            "finished_at": utcnow().isoformat(),
        },
    )
    assert completed.status_code == 200, completed.text

    offers = client.get("/api/v1/admin/updates/offers", headers=admin_headers)
    assert offers.status_code == 200, offers.text
    body = offers.json()
    assert len(body) == 1
    assert body[0]["source"] == "winget"
    assert body[0]["update_key"] == "Notepad++.Notepad++"

    summary = client.get("/api/v1/admin/updates/summary", headers=admin_headers)
    assert summary.status_code == 200, summary.text
    assert summary.json()["total_available"] == 1

    history = client.get("/api/v1/admin/updates/history", headers=admin_headers)
    assert history.status_code == 200, history.text
    assert history.json()[0]["lifecycle_state"] == "scan_succeeded"
    assert history.json()[0]["summary"] == "available=1, installed=0, failed=0, remaining=1"


def test_compute_offer_freshness_handles_mixed_timezone_datetimes():
    state, age_hours = compute_offer_freshness(
        datetime(2026, 3, 27, 21, 32, 54, 761020, tzinfo=timezone.utc),
        datetime(2026, 3, 27, 21, 39, 54, 761020),
    )
    assert state == "fresh"
    assert age_hours == 0.12


def test_compute_offer_freshness_handles_legacy_invalid_timestamp():
    state, age_hours = compute_offer_freshness("legacy-invalid", utcnow())
    assert state == "stale"
    assert age_hours is None


def test_scheduler_update_install_requires_approval(db):
    device = _create_device(db)
    schedule = AutomationSchedule(
        tenant_id=DEFAULT_TENANT_ID,
        name="nightly-updates",
        action_type="update_install",
        scope_type="tenant",
        scope_id=None,
        interval_seconds=3600,
        timezone="UTC",
        jitter_seconds=0,
        enabled=True,
        payload_json={"sources": ["winget", "windows_update"]},
        next_run_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        created_by="test",
    )
    db.add(schedule)
    db.commit()

    processed = process_due_automation_schedules(db, max_enqueues=10)
    db.commit()
    assert processed == 0

    schedule.next_run_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.add(schedule)
    db.add(
        UpdateApproval(
            tenant_id=DEFAULT_TENANT_ID,
            scope_type="tenant",
            scope_id=None,
            status="approved",
            sources_json=["winget", "windows_update"],
            windows_classifications_json=["security", "quality"],
            reboot_policy="defer",
            approval_required=True,
            created_by="test",
            approved_at=utcnow(),
        )
    )
    db.commit()

    processed = process_due_automation_schedules(db, max_enqueues=10)
    db.commit()
    assert processed == 1

    command = db.scalar(
        select(DeviceCommand)
        .where(DeviceCommand.device_id == device.id)
        .order_by(DeviceCommand.created_at.desc())
    )
    assert command is not None
    assert command.payload["op"] == "update_install"
    assert command.payload["trigger"] == "automation_schedule"


def test_scheduler_update_scan_skips_unsupported_or_duplicate(db):
    supported = _create_device(db, token="supported")
    unsupported = _create_device(db, token="unsupported")
    unsupported.agent_version = "0.18.2"
    db.add(unsupported)
    db.flush()
    existing = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=supported.id,
        type=DeviceCommandType.one_off,
        payload={"source": "updates", "op": "update_scan", "trigger": "manual_api"},
        status=DeviceCommandStatus.pending,
        created_at=utcnow(),
    )
    db.add(existing)
    schedule = AutomationSchedule(
        tenant_id=DEFAULT_TENANT_ID,
        name="nightly-update-scan",
        action_type="update_scan",
        scope_type="tenant",
        scope_id=None,
        interval_seconds=3600,
        timezone="UTC",
        jitter_seconds=0,
        enabled=True,
        payload_json={"sources": ["winget", "windows_update"]},
        next_run_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        created_by="test",
    )
    db.add(schedule)
    db.commit()

    processed = process_due_automation_schedules(db, max_enqueues=10)
    db.commit()
    assert processed == 0

    rows = list(
        db.scalars(
            select(DeviceCommand)
            .where(DeviceCommand.type == DeviceCommandType.one_off)
            .order_by(DeviceCommand.created_at.asc())
        ).all()
    )
    assert len(rows) == 1
    assert rows[0].id == existing.id


def test_history_classifies_install_reboot_pending_and_failures(client, db, admin_headers):
    token = "device-update-install-state"
    device = _create_device(db, token=token)

    install_cmd = DeviceCommand(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        type=DeviceCommandType.one_off,
        payload={"source": "updates", "op": "update_install", "trigger": "manual_api"},
        status=DeviceCommandStatus.leased,
        created_at=datetime.now(timezone.utc),
    )
    db.add(install_cmd)
    db.commit()

    history = client.get("/api/v1/admin/updates/history", headers=admin_headers)
    assert history.status_code == 200, history.text
    assert history.json()[0]["lifecycle_state"] == "installing"

    install_cmd.status = DeviceCommandStatus.succeeded
    install_cmd.finished_at = utcnow()
    install_cmd.output = json.dumps(
        {
            "counts": {"available": 0, "installed": 2, "failed": 0, "remaining": 0},
            "reboot_required": True,
            "reboot_deferred": True,
        }
    )
    db.add(install_cmd)
    db.commit()

    history = client.get("/api/v1/admin/updates/history", headers=admin_headers)
    assert history.status_code == 200, history.text
    assert history.json()[0]["lifecycle_state"] == "reboot_pending"

    install_cmd.status = DeviceCommandStatus.failed
    install_cmd.error = (
        "update_install exit_code=1: winget is not available"
        "\n|\n/\nstdout_tail=winget stdout line 1\n|\n/\nwinget stdout line 2"
    )
    install_cmd.output = json.dumps(
        {
            "stderr": "winget is not available\n|\n/\n-",
            "stdout": "winget stdout line 1\n|\n/\nwinget stdout line 2",
        }
    )
    db.add(install_cmd)
    db.commit()

    history = client.get("/api/v1/admin/updates/history", headers=admin_headers)
    assert history.status_code == 200, history.text
    assert history.json()[0]["lifecycle_state"] == "failed"
    assert history.json()[0]["failure_class"] == "missing_dependency"
    assert "\n|\n" not in history.json()[0]["summary"]
    assert history.json()[0]["output"]["stdout"] == "winget stdout line 1\nwinget stdout line 2"


def test_microsoft365_sync_emits_update_insights(db, monkeypatch):
    monkeypatch.setattr(settings, "integration_worker_stub_mode", True)
    connection = TenantIntegrationConnection(
        tenant_id=DEFAULT_TENANT_ID,
        provider="microsoft365",
        display_name="M365",
        enabled=True,
        status="connected",
        config={},
        secrets_enc={},
        updated_by="test",
        updated_at=utcnow(),
    )
    db.add(connection)
    db.commit()

    monkeypatch.setattr(
        "baseliner_server.services.integration_sync._synthetic_inventory",
        lambda: {
            "entra_users": [],
            "entra_groups": [],
            "entra_group_memberships": [],
            "entra_devices": [],
            "intune_managed_devices": [
                {
                    "id": "managed-device-1",
                    "deviceName": "WINDOWS-01",
                    "operatingSystem": "Windows",
                    "osVersion": "10.0.22631",
                    "complianceState": "noncompliant",
                    "lastSyncDateTime": "2026-03-09T00:00:00Z",
                }
            ],
            "intune_device_configurations": [],
            "intune_windows_update_rings": [],
            "intune_device_compliance_policies": [],
        },
    )

    enqueue_sync_job(
        db,
        tenant_id=DEFAULT_TENANT_ID,
        connection=connection,
        sync_type="manual",
        trigger="test",
        reason="test",
        requested_by="test",
    )
    db.commit()

    processed = process_pending_sync_jobs(db, max_jobs=10)
    db.commit()
    assert processed == 1

    insights = list(
        db.scalars(
            select(TenantIntegrationInsight).where(
                TenantIntegrationInsight.tenant_id == DEFAULT_TENANT_ID,
                TenantIntegrationInsight.provider == "microsoft365",
            )
        ).all()
    )
    assert {row.insight_key for row in insights} >= {
        "microsoft365:intune-update-posture:managed-device-1",
        "microsoft365:intune-update-rings:missing",
    }


def test_offers_api_returns_freshness_and_ownership_enrichment(client, db, admin_headers):
    """Offers endpoint returns server-computed freshness and ownership fields."""
    device = _create_device(db)

    # Library item that matches the winget offer
    library_item = SoftwareLibraryItem(
        tenant_id=DEFAULT_TENANT_ID,
        name="Notepad++",
        source_type=SoftwareSourceType.winget,
        scope=SoftwareLibraryScope.local,
        winget_id="Notepad++.Notepad++",
        active=True,
    )
    db.add(library_item)
    db.commit()

    # Fresh winget offer matching the library item
    fresh_offer = DeviceUpdateOffer(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        source="winget",
        update_key="Notepad++.Notepad++",
        title="Notepad++",
        classification="software",
        kb_ids_json=[],
        reboot_required=False,
        status="available",
        raw={},
        detected_at=utcnow(),
        last_seen_at=utcnow(),
    )
    # Stale windows_update offer
    stale_offer = DeviceUpdateOffer(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        source="windows_update",
        update_key="kb5031356",
        title="2023-09 Cumulative Update",
        classification="quality",
        kb_ids_json=["KB5031356"],
        reboot_required=True,
        status="available",
        raw={},
        detected_at=utcnow() - timedelta(hours=96),
        last_seen_at=utcnow() - timedelta(hours=96),
    )
    db.add_all([fresh_offer, stale_offer])
    db.commit()

    resp = client.get(
        f"/api/v1/admin/updates/offers?device_id={device.id}",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    rows = {r["source"]: r for r in resp.json()}

    # Freshness: winget offer just created → fresh
    winget_row = rows["winget"]
    assert winget_row["device_hostname"] == "windows-host"
    assert winget_row["freshness_state"] == "fresh"
    assert winget_row["freshness_age_hours"] is not None
    assert winget_row["freshness_age_hours"] < 24.0

    # Ownership: matches library item, no policy assignment on this device → library_managed
    assert winget_row["ownership_state"] == "library_managed"
    assert winget_row["ownership_library_item_id"] == str(library_item.id)
    assert winget_row["ownership_library_item_name"] == "Notepad++"

    # Freshness: windows_update offer is 96 hours old → stale
    wu_row = rows["windows_update"]
    assert wu_row["freshness_state"] == "stale"
    assert wu_row["freshness_age_hours"] is not None
    assert wu_row["freshness_age_hours"] >= 72.0

    # Ownership: windows_update source → windows_update ownership
    assert wu_row["ownership_state"] == "windows_update"
    assert wu_row["ownership_library_item_id"] is None


def test_offers_api_ad_hoc_for_unmanaged_winget(client, db, admin_headers):
    """Winget offer with no library or policy match returns ad_hoc ownership."""
    device = _create_device(db)

    offer = DeviceUpdateOffer(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        source="winget",
        update_key="SomePublisher.SomeTool",
        title="Some Tool",
        classification="software",
        kb_ids_json=[],
        reboot_required=False,
        status="available",
        raw={},
        detected_at=utcnow(),
        last_seen_at=utcnow(),
    )
    db.add(offer)
    db.commit()

    resp = client.get(
        f"/api/v1/admin/updates/offers?device_id={device.id}",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()[0]
    assert row["ownership_state"] == "ad_hoc"
    assert row["ownership_library_item_id"] is None


def test_offers_api_marks_tenant_policy_defined_winget_packages(client, db, admin_headers):
    device = _create_device(db)

    library_item = SoftwareLibraryItem(
        tenant_id=DEFAULT_TENANT_ID,
        name="Slack",
        source_type=SoftwareSourceType.winget,
        scope=SoftwareLibraryScope.local,
        winget_id="SlackTechnologies.Slack",
        active=True,
    )
    db.add(library_item)
    db.commit()

    upsert = client.post(
        "/api/v1/admin/policies",
        headers=admin_headers,
        json={
            "name": "Slack Standard",
            "description": "Keep Slack governed",
            "schema_version": "1.0",
            "is_active": True,
            "document": {
                "resources": [
                    {
                        "type": "software.library_item",
                        "id": str(library_item.id),
                        "ensure": "present",
                    }
                ]
            },
        },
    )
    assert upsert.status_code == 200, upsert.text

    db.add(
        DeviceUpdateOffer(
            tenant_id=DEFAULT_TENANT_ID,
            device_id=device.id,
            source="winget",
            update_key="SlackTechnologies.Slack",
            title="Slack",
            classification="software",
            kb_ids_json=[],
            reboot_required=False,
            status="available",
            raw={},
            detected_at=utcnow(),
            last_seen_at=utcnow(),
        )
    )
    db.commit()

    resp = client.get("/api/v1/admin/updates/offers", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    row = resp.json()[0]
    assert row["device_hostname"] == "windows-host"
    assert row["ownership_state"] == "managed_by_policy"
    assert row["ownership_library_item_id"] == str(library_item.id)
    assert row["ownership_library_item_name"] == "Slack"


def test_summary_includes_staleness_metrics(client, db, admin_headers):
    """Updates summary returns stale_offer_count, stale_device_count, aging_offer_count."""
    device = _create_device(db)

    # Fresh offer
    db.add(
        DeviceUpdateOffer(
            tenant_id=DEFAULT_TENANT_ID,
            device_id=device.id,
            source="winget",
            update_key="fresh-pkg",
            title="Fresh",
            classification="software",
            kb_ids_json=[],
            reboot_required=False,
            status="available",
            raw={},
            detected_at=utcnow(),
            last_seen_at=utcnow(),
        )
    )
    # Aging offer (30 hours old)
    db.add(
        DeviceUpdateOffer(
            tenant_id=DEFAULT_TENANT_ID,
            device_id=device.id,
            source="winget",
            update_key="aging-pkg",
            title="Aging",
            classification="software",
            kb_ids_json=[],
            reboot_required=False,
            status="available",
            raw={},
            detected_at=utcnow() - timedelta(hours=30),
            last_seen_at=utcnow() - timedelta(hours=30),
        )
    )
    # Stale offer (80 hours old)
    db.add(
        DeviceUpdateOffer(
            tenant_id=DEFAULT_TENANT_ID,
            device_id=device.id,
            source="winget",
            update_key="stale-pkg",
            title="Stale",
            classification="software",
            kb_ids_json=[],
            reboot_required=False,
            status="available",
            raw={},
            detected_at=utcnow() - timedelta(hours=80),
            last_seen_at=utcnow() - timedelta(hours=80),
        )
    )
    db.commit()

    resp = client.get("/api/v1/admin/updates/summary", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["total_available"] == 3
    assert body["stale_offer_count"] == 1
    assert body["stale_device_count"] == 1
    assert body["aging_offer_count"] == 1
