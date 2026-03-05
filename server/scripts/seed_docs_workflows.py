#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_SRC = REPO_ROOT / "server" / "src"
if str(SERVER_SRC) not in sys.path:
    sys.path.insert(0, str(SERVER_SRC))

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, ensure_default_tenant  # noqa: E402
from baseliner_server.db.models import (  # noqa: E402
    AssignmentMode,
    ComplianceException,
    ComplianceExceptionStatus,
    ComplianceJob,
    ComplianceJobStatus,
    ComplianceJobType,
    ComplianceWaiverType,
    Control,
    Device,
    DeviceGroup,
    DeviceGroupMembership,
    DeviceGroupMembershipMode,
    DeviceOfflineState,
    EvidenceExport,
    EvidenceExportStatus,
    IncidentAction,
    IncidentActionQueue,
    IncidentRecord,
    OnboardingPlan,
    Policy,
    PolicyAssignment,
    PolicyResourceControl,
    RemediationBinding,
    RemediationPlaybook,
    RemediationPlaybookRun,
    RemediationPlaybookStep,
    ReportPreset,
    Run,
    RunItem,
    RunKind,
    RunStatus,
    ScriptLibraryItem,
    ScriptLibraryScope,
    ScriptLibrarySupportTier,
    ScriptLibraryVersion,
    ScriptVersionStatus,
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    SoftwareLibrarySupportTier,
    SoftwareLibraryVersion,
    SoftwareSourceType,
    SoftwareVersionStatus,
    StepStatus,
)
from baseliner_server.db.session import SessionLocal  # noqa: E402
from baseliner_server.services.compliance_controls import (  # noqa: E402
    sync_policy_resource_controls,  # noqa: E402
)


@dataclass
class SeedState:
    tenant_id: uuid.UUID
    devices: dict[str, Device]
    groups: dict[str, DeviceGroup]
    policies: dict[str, Policy]
    script_item: ScriptLibraryItem | None
    software_item: SoftwareLibraryItem | None


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _month_start(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _reset_core(session, tenant_id: uuid.UUID) -> None:
    session.execute(
        delete(RemediationPlaybookStep).where(
            RemediationPlaybookStep.playbook_run_id.in_(
                select(RemediationPlaybookRun.id).where(
                    RemediationPlaybookRun.tenant_id == tenant_id
                )
            )
        )
    )
    session.execute(delete(IncidentActionQueue).where(IncidentActionQueue.tenant_id == tenant_id))
    session.execute(delete(IncidentAction).where(IncidentAction.tenant_id == tenant_id))
    session.execute(delete(IncidentRecord).where(IncidentRecord.tenant_id == tenant_id))
    session.execute(delete(RemediationBinding).where(RemediationBinding.tenant_id == tenant_id))
    session.execute(
        delete(RemediationPlaybookRun).where(RemediationPlaybookRun.tenant_id == tenant_id)
    )
    session.execute(delete(RemediationPlaybook).where(RemediationPlaybook.tenant_id == tenant_id))

    session.execute(delete(RunItem).where(RunItem.tenant_id == tenant_id))
    session.execute(delete(Run).where(Run.tenant_id == tenant_id))

    session.execute(delete(ComplianceException).where(ComplianceException.tenant_id == tenant_id))
    session.execute(delete(ComplianceJob).where(ComplianceJob.tenant_id == tenant_id))
    session.execute(delete(EvidenceExport).where(EvidenceExport.tenant_id == tenant_id))
    session.execute(delete(ReportPreset).where(ReportPreset.tenant_id == tenant_id))

    session.execute(delete(OnboardingPlan).where(OnboardingPlan.tenant_id == tenant_id))
    session.execute(delete(PolicyAssignment).where(PolicyAssignment.tenant_id == tenant_id))
    session.execute(
        delete(PolicyResourceControl).where(PolicyResourceControl.tenant_id == tenant_id)
    )
    session.execute(delete(Control).where(Control.tenant_id == tenant_id))
    session.execute(delete(Policy).where(Policy.tenant_id == tenant_id))

    session.execute(
        delete(DeviceGroupMembership).where(DeviceGroupMembership.tenant_id == tenant_id)
    )
    session.execute(delete(DeviceGroup).where(DeviceGroup.tenant_id == tenant_id))
    session.execute(delete(DeviceOfflineState).where(DeviceOfflineState.tenant_id == tenant_id))

    session.execute(
        delete(ScriptLibraryVersion).where(
            ScriptLibraryVersion.script_item_id.in_(
                select(ScriptLibraryItem.id).where(ScriptLibraryItem.tenant_id == tenant_id)
            )
        )
    )
    session.execute(
        delete(SoftwareLibraryVersion).where(
            SoftwareLibraryVersion.software_item_id.in_(
                select(SoftwareLibraryItem.id).where(SoftwareLibraryItem.tenant_id == tenant_id)
            )
        )
    )
    session.execute(delete(ScriptLibraryItem).where(ScriptLibraryItem.tenant_id == tenant_id))
    session.execute(delete(SoftwareLibraryItem).where(SoftwareLibraryItem.tenant_id == tenant_id))

    session.execute(delete(Device).where(Device.tenant_id == tenant_id))
    session.commit()


def _create_core_seed(session, tenant_id: uuid.UUID) -> SeedState:
    now = _utc_now()

    devices: dict[str, Device] = {}
    for idx, row in enumerate(
        [
            ("HQ-LAPTOP-22", "Windows-11-22H2", {"site": "HQ", "role": "tech"}),
            ("MSP-CLIENTA-WS01", "Windows-11-23H2", {"site": "ClientA", "role": "workstation"}),
            ("MSP-CLIENTB-WS07", "Windows-10-22H2", {"site": "ClientB", "role": "workstation"}),
            ("MSP-CLIENTB-SRV01", "Windows-Server-2022", {"site": "ClientB", "role": "server"}),
        ]
    ):
        host, os_ver, tags = row
        device = Device(
            tenant_id=tenant_id,
            device_key=f"docs-{host.lower()}",
            hostname=host,
            os="windows",
            os_version=os_ver,
            arch="x64",
            agent_version="1.12.3",
            tags=tags,
            device_attributes={"asset": {"site": tags["site"], "role": tags["role"]}},
            enrolled_at=now - timedelta(days=7 + idx),
            last_seen_at=now - timedelta(minutes=(idx + 1) * 6),
            auth_token_hash=_sha256(f"docs-token-{host}"),
        )
        session.add(device)
        devices[host] = device

    workstations = DeviceGroup(
        tenant_id=tenant_id,
        name="Workstations",
        description="Primary workstation assignment scope for docs walkthroughs",
        membership_mode=DeviceGroupMembershipMode.static,
        priority=80,
        owner="docs-seed",
    )
    pilot = DeviceGroup(
        tenant_id=tenant_id,
        name="Pilot",
        description="Canary scope for onboarding plan demos",
        membership_mode=DeviceGroupMembershipMode.static,
        priority=100,
        owner="docs-seed",
    )
    session.add_all([workstations, pilot])
    session.flush()

    for host in ["HQ-LAPTOP-22", "MSP-CLIENTA-WS01", "MSP-CLIENTB-WS07"]:
        session.add(
            DeviceGroupMembership(
                tenant_id=tenant_id,
                group_id=workstations.id,
                device_id=devices[host].id,
                matched=True,
                matched_at=now,
                reason={"source": "docs-seed"},
                group_expression_version=1,
            )
        )
    session.add(
        DeviceGroupMembership(
            tenant_id=tenant_id,
            group_id=pilot.id,
            device_id=devices["HQ-LAPTOP-22"].id,
            matched=True,
            matched_at=now,
            reason={"source": "docs-seed"},
            group_expression_version=1,
        )
    )

    baseline_policy_doc = {
        "resources": [
            {
                "type": "winget.package",
                "id": "notepad++.notepad++",
                "name": "Notepad++",
                "package_id": "Notepad++.Notepad++",
                "ensure": "present",
                "controls": [
                    {
                        "framework": "CIS-Controls-v8",
                        "control_id": "4.1",
                        "title": "Secure configuration process",
                        "severity": "high",
                    },
                    {
                        "framework": "NIST-800-53",
                        "control_id": "CM-6",
                        "title": "Configuration settings",
                        "severity": "medium",
                    },
                ],
            },
            {
                "type": "script.powershell",
                "id": "security-baseline",
                "name": "Security Baseline Script",
                "ensure": "present",
                "controls": [
                    {
                        "framework": "CIS-Controls-v8",
                        "control_id": "7.2",
                        "title": "Establish and maintain secure configurations",
                        "severity": "high",
                    }
                ],
            },
        ]
    }

    baseline_policy = Policy(
        tenant_id=tenant_id,
        name="Baseliner Workstation Baseline",
        description="Baseline pack used throughout customer docs walkthroughs",
        schema_version="1.0",
        document=baseline_policy_doc,
        is_active=True,
    )
    patch_policy = Policy(
        tenant_id=tenant_id,
        name="Patch Cadence Guard",
        description="Targeted patch cadence policy for rollout examples",
        schema_version="1.0",
        document={
            "resources": [
                {
                    "type": "winget.package",
                    "id": "7zip.7zip",
                    "name": "7-Zip",
                    "package_id": "7zip.7zip",
                    "ensure": "present",
                    "controls": [
                        {
                            "framework": "CIS-Controls-v8",
                            "control_id": "7.4",
                            "title": "Apply patching updates",
                            "severity": "medium",
                        }
                    ],
                }
            ]
        },
        is_active=True,
    )
    session.add_all([baseline_policy, patch_policy])
    session.flush()

    sync_policy_resource_controls(
        session,
        tenant_id=tenant_id,
        policy_id=baseline_policy.id,
        document=baseline_policy.document,
    )
    sync_policy_resource_controls(
        session,
        tenant_id=tenant_id,
        policy_id=patch_policy.id,
        document=patch_policy.document,
    )

    session.add_all(
        [
            PolicyAssignment(
                tenant_id=tenant_id,
                group_id=workstations.id,
                policy_id=baseline_policy.id,
                mode=AssignmentMode.audit,
                priority=80,
                active=True,
            ),
            PolicyAssignment(
                tenant_id=tenant_id,
                group_id=pilot.id,
                policy_id=patch_policy.id,
                mode=AssignmentMode.audit,
                priority=100,
                active=True,
            ),
            PolicyAssignment(
                tenant_id=tenant_id,
                device_id=devices["HQ-LAPTOP-22"].id,
                policy_id=patch_policy.id,
                mode=AssignmentMode.enforce,
                priority=120,
                active=True,
            ),
        ]
    )

    onboarding = OnboardingPlan(
        tenant_id=tenant_id,
        name="Primary Endpoint Rollout",
        description="Canary-first rollout for workstation baseline",
        mode="audit",
        rollout_strategy="canary",
        policy_ids=[str(baseline_policy.id), str(patch_policy.id)],
        target_group_ids=[str(workstations.id)],
        canary_group_ids=[str(pilot.id)],
        paused=False,
        created_by="docs-seed",
    )
    session.add(onboarding)

    script_body = 'Write-Output "Baseliner security baseline check"\nexit 0\n'
    script_item = ScriptLibraryItem(
        scope=ScriptLibraryScope.local,
        tenant_id=tenant_id,
        name="Repair Network Adapter",
        description="Doc seed remediation script",
        support_tier=ScriptLibrarySupportTier.local,
        language="powershell",
        body=script_body,
        sha256=_sha256(script_body),
        active=True,
        created_by_actor_type="admin",
        created_by_actor_id="docs-seed",
    )
    session.add(script_item)
    session.flush()

    script_version = ScriptLibraryVersion(
        script_item_id=script_item.id,
        created_by="docs-seed",
        content=script_body,
        content_sha256=_sha256(script_body),
        status=ScriptVersionStatus.published,
        message="Initial published docs fixture",
    )
    session.add(script_version)
    session.flush()
    script_item.latest_published_version_id = script_version.id

    software_item = SoftwareLibraryItem(
        scope=SoftwareLibraryScope.local,
        tenant_id=tenant_id,
        name="Dropbox Stable",
        publisher="Dropbox",
        description="Doc seed software package",
        category="productivity",
        support_tier=SoftwareLibrarySupportTier.local,
        source_type=SoftwareSourceType.winget,
        winget_id="Dropbox.Dropbox",
        winget_source="winget",
        winget_version="181.4.5678",
        install_timeout_seconds=1800,
        pre_install_script_id=script_item.id,
        post_install_script_id=script_item.id,
        active=True,
        created_by_actor_type="admin",
        created_by_actor_id="docs-seed",
    )
    session.add(software_item)
    session.flush()

    software_def = {
        "source_type": "winget",
        "winget_id": "Dropbox.Dropbox",
        "winget_version": "181.4.5678",
        "ensure": "present",
        "pre_install_script_id": str(script_item.id),
        "post_install_script_id": str(script_item.id),
    }
    software_version = SoftwareLibraryVersion(
        software_item_id=software_item.id,
        created_by="docs-seed",
        status=SoftwareVersionStatus.published,
        schema_version=1,
        definition_json=software_def,
        definition_sha256=_sha256(json.dumps(software_def, sort_keys=True)),
        message="Initial published docs fixture",
    )
    session.add(software_version)
    session.flush()
    software_item.latest_published_version_id = software_version.id

    run_specs = [
        (
            "HQ-LAPTOP-22",
            baseline_policy,
            RunStatus.succeeded,
            True,
            True,
            StepStatus.ok,
            StepStatus.ok,
            StepStatus.ok,
            "notepad++.notepad++",
        ),
        (
            "MSP-CLIENTA-WS01",
            baseline_policy,
            RunStatus.partial,
            False,
            False,
            StepStatus.ok,
            StepStatus.fail,
            StepStatus.fail,
            "notepad++.notepad++",
        ),
        (
            "MSP-CLIENTB-WS07",
            baseline_policy,
            RunStatus.succeeded,
            True,
            True,
            StepStatus.ok,
            StepStatus.ok,
            StepStatus.ok,
            "security-baseline",
        ),
        (
            "MSP-CLIENTB-SRV01",
            patch_policy,
            RunStatus.failed,
            False,
            False,
            StepStatus.fail,
            StepStatus.not_run,
            StepStatus.not_run,
            "7zip.7zip",
        ),
    ]

    for i, (
        host,
        policy,
        run_status,
        compliant_before,
        compliant_after,
        detect,
        remediate,
        validate,
        resource_id,
    ) in enumerate(run_specs):
        started_at = now - timedelta(hours=8 - i)
        run = Run(
            tenant_id=tenant_id,
            device_id=devices[host].id,
            started_at=started_at,
            ended_at=started_at + timedelta(minutes=4),
            effective_policy_hash=_sha256(f"{policy.id}:{host}:{i}"),
            kind=RunKind.apply,
            status=run_status,
            policy_snapshot={"policy_id": str(policy.id), "policy_name": policy.name},
            summary={
                "items_total": 1,
                "items_failed": 0 if run_status == RunStatus.succeeded else 1,
                "items_changed": 1 if compliant_before is False and compliant_after is True else 0,
            },
            agent_version="1.12.3",
        )
        session.add(run)
        session.flush()

        session.add(
            RunItem(
                tenant_id=tenant_id,
                run_id=run.id,
                resource_type="winget.package"
                if resource_id != "security-baseline"
                else "script.powershell",
                resource_id=resource_id,
                name="Docs Fixture Resource",
                ordinal=1,
                compliant_before=compliant_before,
                compliant_after=compliant_after,
                changed=compliant_before is False and compliant_after is True,
                reboot_required=False,
                status_detect=detect,
                status_remediate=remediate,
                status_validate=validate,
                started_at=started_at,
                ended_at=started_at + timedelta(minutes=3),
                evidence={"source": "docs-seed"},
                controls_json=[],
                error={} if run_status == RunStatus.succeeded else {"type": "validation_failed"},
            )
        )

    session.add(
        ComplianceException(
            tenant_id=tenant_id,
            baseline_pack_id=baseline_policy.id,
            framework="CIS-Controls-v8",
            control_id="4.1",
            device_id=devices["MSP-CLIENTA-WS01"].id,
            all_devices=False,
            status=ComplianceExceptionStatus.approved,
            waiver_type=ComplianceWaiverType.temporary,
            reason="Documented maintenance window accepted by customer",
            attachments=[{"name": "Change ticket", "id": "CHG-2015"}],
            created_by="docs-seed",
            approved_by="docs-seed",
            approved_at=now - timedelta(hours=2),
            expires_at=now + timedelta(days=14),
        )
    )

    month_start = _month_start(now)
    session.add(
        EvidenceExport(
            tenant_id=tenant_id,
            baseline_pack_id=baseline_policy.id,
            month_start=month_start,
            include_exceptions=True,
            status=EvidenceExportStatus.completed,
            requested_by="docs-seed",
            storage_backend="filesystem",
            object_key=None,
            file_path="/tmp/baseliner-exports/docs-export.zip",
            content_type="application/zip",
            file_size_bytes=184220,
            checksum_sha256=_sha256("docs-export"),
            filters_json={"framework": "CIS-Controls-v8", "report_slug": "compliance-posture"},
            completed_at=now - timedelta(minutes=15),
            expires_at=now + timedelta(days=30),
        )
    )

    session.add(
        ComplianceJob(
            tenant_id=tenant_id,
            job_type=ComplianceJobType.snapshot,
            status=ComplianceJobStatus.completed,
            requested_by="docs-seed",
            request_payload={"baseline_pack_id": str(baseline_policy.id), "level": "both"},
            result_payload={"controls_total": 3, "devices_total": 4},
            started_at=now - timedelta(minutes=30),
            completed_at=now - timedelta(minutes=28),
        )
    )

    session.add(
        ReportPreset(
            tenant_id=tenant_id,
            name="Ops Daily Review",
            report_slug="ops-health",
            filters_json={"window_days": 30, "report_slug": "ops-health"},
            is_default=True,
            created_by="docs-seed",
            updated_by="docs-seed",
        )
    )

    session.commit()

    return SeedState(
        tenant_id=tenant_id,
        devices=devices,
        groups={"Workstations": workstations, "Pilot": pilot},
        policies={"baseline": baseline_policy, "patch": patch_policy},
        script_item=script_item,
        software_item=software_item,
    )


def _seed_reports_incidents(session, state: SeedState) -> None:
    now = _utc_now()
    tenant_id = state.tenant_id

    target_device = state.devices["HQ-LAPTOP-22"]
    baseline_policy = state.policies["baseline"]

    for idx in range(3):
        started_at = now - timedelta(minutes=20 + idx * 8)
        run = Run(
            tenant_id=tenant_id,
            device_id=target_device.id,
            started_at=started_at,
            ended_at=started_at + timedelta(minutes=2),
            effective_policy_hash=_sha256(f"incident:{idx}"),
            kind=RunKind.apply,
            status=RunStatus.failed,
            policy_snapshot={
                "policy_id": str(baseline_policy.id),
                "policy_name": baseline_policy.name,
            },
            summary={"items_total": 1, "items_failed": 1, "items_changed": 0},
            agent_version="1.12.3",
        )
        session.add(run)
        session.flush()

        session.add(
            RunItem(
                tenant_id=tenant_id,
                run_id=run.id,
                resource_type="winget.package",
                resource_id="dropbox-1812",
                name="Dropbox Stable",
                ordinal=1,
                compliant_before=False,
                compliant_after=False,
                changed=False,
                reboot_required=False,
                status_detect=StepStatus.ok,
                status_remediate=StepStatus.fail,
                status_validate=StepStatus.not_run,
                started_at=started_at,
                ended_at=started_at + timedelta(minutes=2),
                evidence={"error_signature": "Installer timeout"},
                controls_json=[],
                error={"type": "remediation_failed", "message": "Installer timeout"},
            )
        )

    playbook = RemediationPlaybook(
        tenant_id=tenant_id,
        resource_type="script.powershell",
        resource_id="repair-network",
        fix_script_id=state.script_item.id if state.script_item else None,
        fix_params_json={"mode": "quick"},
        enabled=True,
        created_by="docs-seed",
    )
    session.add(playbook)
    session.flush()

    session.add(
        RemediationBinding(
            tenant_id=tenant_id,
            trigger_type="resource",
            trigger_value="script.powershell:repair-network",
            remediation_playbook_id=playbook.id,
            enabled=True,
            priority=100,
            conditions_json={"source": "docs-seed"},
        )
    )

    playbook_run = RemediationPlaybookRun(
        tenant_id=tenant_id,
        playbook_id=playbook.id,
        device_id=target_device.id,
        resource_type="script.powershell",
        resource_id="repair-network",
        trigger_reason="manual",
        status="queued",
        created_at=now - timedelta(minutes=12),
        updated_at=now - timedelta(minutes=8),
    )
    session.add(playbook_run)
    session.flush()

    session.add(
        RemediationPlaybookStep(
            playbook_run_id=playbook_run.id,
            step_ordinal=1,
            step_type="retry_run",
            status="succeeded",
            started_at=now - timedelta(minutes=11),
            ended_at=now - timedelta(minutes=10),
            result_json={"source": "docs-seed"},
            error_json={},
        )
    )

    incident = IncidentRecord(
        tenant_id=tenant_id,
        incident_key=f"device:{target_device.id}:triage",
        incident_type="device_health",
        incident_class="device_health",
        state="in_progress",
        severity="Critical",
        priority_score=141,
        confidence_score=92,
        title=f"High failure burst on {target_device.hostname}",
        detail="3 failed runs in 24h and stale telemetry over 80m.",
        entity_json={"device_id": str(target_device.id), "hostname": target_device.hostname},
        evidence_json={"failed_runs_24h": 3, "stale_minutes": 86},
        first_seen_at=now - timedelta(hours=3),
        last_seen_at=now - timedelta(minutes=6),
    )
    session.add(incident)
    session.flush()

    session.add(
        IncidentAction(
            tenant_id=tenant_id,
            incident_id=incident.id,
            action_type="assign",
            actor_id="ops@baseliner.local",
            actor_type="admin",
            reason="Ownership",
            note="Taking lead",
            payload_json={},
            result_json={},
            created_at=now - timedelta(minutes=5),
        )
    )

    session.add(
        IncidentActionQueue(
            tenant_id=tenant_id,
            incident_id=incident.id,
            playbook_run_id=playbook_run.id,
            queue_type="approval",
            status="pending",
            risk_level="medium",
            title="Remediation queued: script.powershell:repair-network",
            reason="Awaiting remediation execution",
            assignee=None,
            requested_by="docs-seed",
            created_at=now - timedelta(minutes=4),
            updated_at=now - timedelta(minutes=4),
        )
    )

    session.commit()


def _parse_tenant_id(value: str) -> uuid.UUID:
    raw = (value or "").strip()
    if not raw or raw.lower() == "default":
        return DEFAULT_TENANT_ID
    return uuid.UUID(raw)


def _run_command(command: str, tenant_id: uuid.UUID) -> None:
    session = SessionLocal()
    try:
        ensure_default_tenant(session)
        if command == "reset-core":
            _reset_core(session, tenant_id)
            print(json.dumps({"ok": True, "command": command, "tenant_id": str(tenant_id)}))
            return

        if command == "seed-core":
            state = _create_core_seed(session, tenant_id)
            print(
                json.dumps(
                    {
                        "ok": True,
                        "command": command,
                        "tenant_id": str(tenant_id),
                        "devices": sorted(state.devices.keys()),
                        "groups": sorted(state.groups.keys()),
                        "policies": [state.policies["baseline"].name, state.policies["patch"].name],
                    }
                )
            )
            return

        if command == "seed-reports-incidents":
            state = _create_core_seed(session, tenant_id)
            _seed_reports_incidents(session, state)
            print(json.dumps({"ok": True, "command": command, "tenant_id": str(tenant_id)}))
            return

        if command == "seed-all":
            _reset_core(session, tenant_id)
            state = _create_core_seed(session, tenant_id)
            _seed_reports_incidents(session, state)
            print(
                json.dumps(
                    {
                        "ok": True,
                        "command": command,
                        "tenant_id": str(tenant_id),
                        "devices": sorted(state.devices.keys()),
                        "baseline_policy": state.policies["baseline"].name,
                        "script_item": state.script_item.name if state.script_item else None,
                        "software_item": state.software_item.name if state.software_item else None,
                    }
                )
            )
            return

        raise ValueError(f"Unknown command: {command}")
    finally:
        session.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Seed deterministic docs workflow fixtures for Baseliner UI screenshots."
    )
    parser.add_argument(
        "command", choices=["reset-core", "seed-core", "seed-reports-incidents", "seed-all"]
    )
    parser.add_argument(
        "--tenant-id", default="default", help="Tenant UUID to seed (default: default tenant)."
    )

    args = parser.parse_args()
    tenant_id = _parse_tenant_id(args.tenant_id)
    _run_command(args.command, tenant_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
