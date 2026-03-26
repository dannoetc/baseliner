from __future__ import annotations

import json
import os
import re
import ssl
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from threading import Lock, Thread
from time import monotonic, sleep
from typing import ClassVar, Literal, TypeVar
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from sqlalchemy import func, or_, select

from .db import (
    ControlPlaneDatabase,
    CPActivity,
    CPApiToken,
    CPAuditEvent,
    CPEntitlement,
    CPExternalAssetLink,
    CPExternalFinding,
    CPFeedRevision,
    CPInstance,
    CPInstanceAccess,
    CPInstanceDatabase,
    CPInstancePlacement,
    CPIntegrationConnection,
    CPIntegrationSecret,
    CPIntegrationSyncRun,
    CPLibraryItem,
    CPLibrarySoftwareValidation,
    CPLibrarySoftwareValidationEvidence,
    CPLibrarySoftwareValidationHistory,
    CPNode,
    CPNodeCapacitySnapshot,
    CPNodeEvent,
    CPNodeOnboardingToken,
    CPOrg,
    CPOrgMembership,
    CPProvisioningJob,
    CPProvisioningJobStep,
    CPRolloutConfig,
    CPSupportGrant,
    CPUser,
)
from .feed_export import FeedExportConfig, publish_feed_revision_artifacts
from .models import (
    ActivityItem,
    AlertItem,
    ApiTokenInfo,
    AuditEntry,
    ConnectIntegrationResult,
    DashboardMetrics,
    DatabaseOverview,
    EnableInstanceKeycloakResult,
    EnvironmentSyncResult,
    FeedReleaseRolloutSummary,
    FeedReleaseStage,
    FeedReleaseStatus,
    FeedRevision,
    FeedRevisionDetail,
    FeedRevisionVerifyResult,
    InstanceDatabaseStats,
    InstanceDetail,
    InstanceEvent,
    InstanceFeedStatus,
    InstanceMetrics,
    InstancePlacement,
    InstanceSummary,
    IntegrationConnection,
    IntegrationConnectionHealth,
    IntegrationProvider,
    IntegrationProviderKey,
    IntegrationSyncRun,
    LibraryImpactRevision,
    LibraryImpactSummary,
    LibraryItem,
    LibraryVersion,
    NodeCapacitySnapshot,
    NodeDetail,
    NodeOnboardingTokenSummary,
    NodeSummary,
    PaginatedProvisioningJobs,
    ProvisioningJob,
    ProvisioningJobStep,
    ProvisioningReaperStatus,
    ProvisionPreflightNode,
    ProvisionPreflightResult,
    PublishGuardrailIssue,
    PublishRevisionPreflight,
    RolloutConfig,
    RolloutImages,
    ScriptValidationResult,
    SettingsInfo,
    SoftwareValidationEvidence,
    SoftwareValidationHistory,
    SoftwareValidationQueueItem,
    SoftwareValidationRecord,
    UserAccount,
)
from .provisioning import ProvisioningExecutor


def _now() -> str:
    return datetime.now(tz=UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_timestamp(ts: str) -> datetime:
    normalized = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
    return datetime.fromisoformat(normalized)


def _normalize_sync_status(status: str) -> str:
    normalized = (status or "").strip().lower()
    if normalized in {"succeeded", "success", "ok"}:
        return "synced"
    if normalized in {"running", "queued"}:
        return "pending"
    if normalized in {"error"}:
        return "failed"
    if normalized in {"synced", "pending", "failed", "frozen"}:
        return normalized
    return "pending"


T = TypeVar("T")


def _paginate(items: list[T], page: int, page_size: int) -> tuple[list[T], int]:
    total = len(items)
    start = max(0, (page - 1) * page_size)
    return items[start : start + page_size], total


def _prom_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _prom_sample(metric: str, value: float | int, labels: dict[str, str] | None = None) -> str:
    if not labels:
        return f"{metric} {value}"
    label_text = ",".join(f'{key}="{_prom_escape(text)}"' for key, text in sorted(labels.items()))
    return f"{metric}{{{label_text}}} {value}"


def _canonical_json_sha(payload: dict[str, object]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    return sha256(raw).hexdigest()


def _hash_onboarding_token(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def _normalize_library_type(item_type: str) -> str:
    normalized = (item_type or "").strip().lower()
    if normalized in {"software", "script"}:
        return normalized
    raise ValueError("unsupported library type")


def _parse_compact_labels(raw_labels: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    if not raw_labels:
        return parsed
    for part in raw_labels.split(","):
        key, sep, value = part.partition("=")
        if sep and key.strip():
            parsed[key.strip()] = value.strip()
    return parsed


@dataclass(frozen=True)
class AccessPrincipal:
    actor: str
    email: str
    role: str
    org_id: str
    org_type: str
    via_admin_key: bool = False


def _to_dt(value: str) -> datetime:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    return datetime.fromisoformat(normalized)


@dataclass
class ControlPlaneState:
    db: ControlPlaneDatabase
    provisioning: ProvisioningExecutor
    placement_policy: str = "binpack"
    placement_headroom_slots: int = 0
    node_stale_heartbeat_seconds: int = 300
    provision_async_enabled: bool = True
    provision_running_timeout_seconds: int = 1800
    provision_reaper_interval_seconds: int = 10
    provision_retry_max_attempts: int = 3
    provision_retry_backoff_seconds: int = 2
    bootstrap_node_auto_register: bool = True
    bootstrap_node_name: str = "k3s-localhost"
    bootstrap_node_address: str = "127.0.0.1"
    bootstrap_node_region: str = "us-east-1"
    bootstrap_node_max_instances: int = 200
    control_action_mode: str = "state"
    control_tenant_admin_key: str = ""
    control_tenant_api_timeout_seconds: int = 10
    control_tenant_api_verify_tls: bool = True
    control_tenant_api_origin: str = ""
    control_integrations_stub_mode: bool = True
    feed_public_base_url: str = "https://feed.baseliner.online/feed/v1"
    feed_local_export_dir: str = ""
    feed_private_key: str = ""
    feed_gcs_bucket: str = ""
    feed_gcs_prefix: str = ""
    feed_gcs_project: str = ""
    feed_gcs_impersonate_service_account: str = ""
    lock: Lock = field(default_factory=Lock)
    _job_queue: deque[str] = field(default_factory=deque, init=False, repr=False)
    _worker_running: bool = field(default=False, init=False, repr=False)
    _worker_thread: Thread | None = field(default=None, init=False, repr=False)
    _reaper_last_run_at: str | None = field(default=None, init=False, repr=False)
    _reaper_last_reaped_count: int = field(default=0, init=False, repr=False)
    _reaper_total_reaped_count: int = field(default=0, init=False, repr=False)
    _seed_user_ids: ClassVar[set[str]] = {"user-001", "user-002", "user-003"}
    _seed_user_emails: ClassVar[set[str]] = {
        "avery@baseliner.online",
        "jordan@baseliner.online",
        "riley@baseliner.online",
    }

    @classmethod
    def from_database(
        cls,
        db: ControlPlaneDatabase,
        provisioning: ProvisioningExecutor,
        placement_policy: str = "binpack",
        placement_headroom_slots: int = 0,
        node_stale_heartbeat_seconds: int = 300,
        seed_fixtures: bool = True,
        provision_async_enabled: bool = True,
        provision_running_timeout_seconds: int = 1800,
        provision_reaper_interval_seconds: int = 10,
        provision_retry_max_attempts: int = 3,
        provision_retry_backoff_seconds: int = 2,
        bootstrap_node_auto_register: bool = True,
        bootstrap_node_name: str = "k3s-localhost",
        bootstrap_node_address: str = "127.0.0.1",
        bootstrap_node_region: str = "us-east-1",
        bootstrap_node_max_instances: int = 200,
        control_action_mode: str = "state",
        control_tenant_admin_key: str = "",
        control_tenant_api_timeout_seconds: int = 10,
        control_tenant_api_verify_tls: bool = True,
        control_tenant_api_origin: str = "",
        control_integrations_stub_mode: bool = True,
        feed_public_base_url: str = "https://feed.baseliner.online/feed/v1",
        feed_local_export_dir: str = "",
        feed_private_key: str = "",
        feed_gcs_bucket: str = "",
        feed_gcs_prefix: str = "",
        feed_gcs_project: str = "",
        feed_gcs_impersonate_service_account: str = "",
    ) -> "ControlPlaneState":
        state = cls(
            db=db,
            provisioning=provisioning,
            placement_policy=placement_policy.strip().lower(),
            placement_headroom_slots=max(0, placement_headroom_slots),
            node_stale_heartbeat_seconds=max(30, node_stale_heartbeat_seconds),
            provision_async_enabled=provision_async_enabled,
            provision_running_timeout_seconds=max(60, provision_running_timeout_seconds),
            provision_reaper_interval_seconds=max(1, provision_reaper_interval_seconds),
            provision_retry_max_attempts=max(1, provision_retry_max_attempts),
            provision_retry_backoff_seconds=max(1, provision_retry_backoff_seconds),
            bootstrap_node_auto_register=bootstrap_node_auto_register,
            bootstrap_node_name=bootstrap_node_name.strip() or "k3s-localhost",
            bootstrap_node_address=bootstrap_node_address.strip() or "127.0.0.1",
            bootstrap_node_region=bootstrap_node_region.strip() or "us-east-1",
            bootstrap_node_max_instances=max(1, bootstrap_node_max_instances),
            control_action_mode=control_action_mode.strip().lower() or "state",
            control_tenant_admin_key=control_tenant_admin_key.strip(),
            control_tenant_api_timeout_seconds=max(1, control_tenant_api_timeout_seconds),
            control_tenant_api_verify_tls=control_tenant_api_verify_tls,
            control_tenant_api_origin=control_tenant_api_origin.strip().rstrip("/"),
            control_integrations_stub_mode=control_integrations_stub_mode,
            feed_public_base_url=feed_public_base_url.strip().rstrip("/"),
            feed_local_export_dir=feed_local_export_dir.strip(),
            feed_private_key=feed_private_key.strip(),
            feed_gcs_bucket=feed_gcs_bucket.strip(),
            feed_gcs_prefix=feed_gcs_prefix.strip(),
            feed_gcs_project=feed_gcs_project.strip(),
            feed_gcs_impersonate_service_account=feed_gcs_impersonate_service_account.strip(),
        )
        if seed_fixtures:
            state.seed_if_empty()
        state.ensure_access_control_foundation()
        if state.bootstrap_node_auto_register:
            state.ensure_bootstrap_node()
        if state.provision_async_enabled:
            state.start_worker()
        return state

    def _ensure_bootstrap_node(self, session, region_hint: str | None = None) -> CPNode:
        target_region = (
            region_hint or self.bootstrap_node_region
        ).strip() or self.bootstrap_node_region
        existing = session.scalars(
            select(CPNode).where(
                (CPNode.name == self.bootstrap_node_name)
                | (CPNode.address == self.bootstrap_node_address)
            )
        ).first()
        if existing is None:
            node = CPNode(
                id=f"node-{uuid4().hex[:8]}",
                name=self.bootstrap_node_name,
                address=self.bootstrap_node_address,
                region=target_region,
                status="offline",
                max_instances=self.bootstrap_node_max_instances,
                current_instances=0,
                last_heartbeat=_now(),
                labels_json={"role": "bootstrap", "provider": "local"},
            )
            session.add(node)
            session.add(
                CPNodeEvent(
                    id=str(uuid4()),
                    node_id=node.id,
                    action="register",
                    reason="auto-registered bootstrap node",
                    timestamp=_now(),
                    metadata_json={"address": self.bootstrap_node_address},
                )
            )
            return node

        existing.region = target_region
        existing.max_instances = max(
            existing.current_instances + 1, self.bootstrap_node_max_instances
        )
        labels = dict(existing.labels_json or {})
        labels.setdefault("role", "bootstrap")
        labels.setdefault("provider", "local")
        existing.labels_json = labels
        return existing

    def ensure_bootstrap_node(self, region_hint: str | None = None) -> NodeDetail:
        with self.lock:
            with self.db.session() as session:
                node = self._ensure_bootstrap_node(session, region_hint=region_hint)
                return self._node_detail(session, node)

    def start_worker(self) -> None:
        if self._worker_running:
            return
        self._worker_running = True
        self._worker_thread = Thread(
            target=self._worker_loop, name="cp-provision-worker", daemon=True
        )
        self._worker_thread.start()

    def shutdown(self) -> None:
        self._worker_running = False
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)
        self._worker_thread = None

    def _enqueue_job(self, job_id: str) -> None:
        with self.lock:
            if job_id not in self._job_queue:
                self._job_queue.append(job_id)

    def _dequeue_job(self) -> str | None:
        with self.lock:
            if not self._job_queue:
                return None
            return self._job_queue.popleft()

    def _worker_loop(self) -> None:
        next_reap_at = monotonic()
        while self._worker_running:
            if monotonic() >= next_reap_at:
                self._reap_stale_running_jobs()
                next_reap_at = monotonic() + self.provision_reaper_interval_seconds

            job_id = self._dequeue_job()
            if job_id is None:
                with self.db.session() as session:
                    pending = session.scalars(
                        select(CPProvisioningJob.id).where(CPProvisioningJob.status == "pending")
                    ).all()
                if pending:
                    for item in pending:
                        self._enqueue_job(item)
                sleep(0.5)
                continue
            try:
                self._execute_provisioning_job(job_id)
            except Exception:
                with self.db.session() as session:
                    job = session.get(CPProvisioningJob, job_id)
                    if job is None or job.status not in {"pending", "running"}:
                        continue
                    step = {
                        "name": "worker",
                        "status": "error",
                        "message": "worker execution failed unexpectedly",
                        "timestamp": _now(),
                    }
                    job.status = "failed"
                    job.finished_at = _now()
                    job.error = "worker execution failed unexpectedly"
                    job.logs_json = [*job.logs_json, *self._format_steps([step])]
                    self._persist_job_steps(session, job.id, [step])

    def _reap_stale_running_jobs(self) -> int:
        timeout_seconds = max(60, self.provision_running_timeout_seconds)
        now_dt = datetime.now(tz=UTC)
        now_ts = _now()
        stale_cutoff = now_dt - timedelta(seconds=timeout_seconds)
        reaped = 0
        with self.db.session() as session:
            running_jobs = session.scalars(
                select(CPProvisioningJob).where(CPProvisioningJob.status == "running")
            ).all()
            for job in running_jobs:
                started_raw = job.started_at or job.created_at
                try:
                    started_at = _parse_timestamp(started_raw)
                except ValueError:
                    started_at = datetime.fromtimestamp(0, tz=UTC)
                if started_at > stale_cutoff:
                    continue
                step = {
                    "name": "worker_reaper",
                    "status": "error",
                    "message": f"running timeout exceeded ({timeout_seconds}s)",
                    "timestamp": now_ts,
                }
                job.status = "failed"
                job.finished_at = now_ts
                job.error = f"running timeout exceeded ({timeout_seconds}s)"
                job.logs_json = [*job.logs_json, *self._format_steps([step])]
                self._persist_job_steps(session, job.id, [step])
                reaped += 1
        with self.lock:
            self._reaper_last_run_at = now_ts
            self._reaper_last_reaped_count = reaped
            self._reaper_total_reaped_count += reaped
        return reaped

    def provisioning_reaper_status(self) -> ProvisioningReaperStatus:
        with self.lock:
            return ProvisioningReaperStatus(
                enabled=self.provision_async_enabled,
                runningTimeoutSeconds=self.provision_running_timeout_seconds,
                reaperIntervalSeconds=self.provision_reaper_interval_seconds,
                lastRunAt=self._reaper_last_run_at,
                lastReapedCount=self._reaper_last_reaped_count,
                totalReapedCount=self._reaper_total_reaped_count,
            )

    def seed_if_empty(self) -> None:
        with self.db.session() as session:
            has_instances = session.scalar(select(CPInstance.id).limit(1)) is not None
            has_nodes = session.scalar(select(CPNode.id).limit(1)) is not None
            if has_instances:
                if not has_nodes:
                    instances = session.scalars(select(CPInstance)).all()
                    session.add(
                        CPNode(
                            id="node-001",
                            name="bootstrap-node",
                            address="127.0.0.1",
                            region="us-east",
                            status="active",
                            max_instances=50,
                            current_instances=len(instances),
                            last_heartbeat=_now(),
                            labels_json={"role": "bootstrap", "provider": "local"},
                        )
                    )
                    session.add(
                        CPNodeCapacitySnapshot(
                            id=str(uuid4()),
                            node_id="node-001",
                            timestamp=_now(),
                            cpu_allocatable_millicores=4000,
                            cpu_used_millicores=min(len(instances) * 300, 4000),
                            memory_allocatable_mb=8192,
                            memory_used_mb=min(len(instances) * 256, 8192),
                            disk_allocatable_gb=200,
                            disk_used_gb=min(len(instances) * 8, 200),
                            instance_count=len(instances),
                        )
                    )
                    for instance in instances:
                        session.add(
                            CPInstancePlacement(
                                instance_id=instance.id,
                                node_id="node-001",
                                assigned_at=_now(),
                                status="assigned",
                            )
                        )
                return

            versions = [
                {
                    "id": "ver-1",
                    "version": "1.2.0",
                    "createdAt": "2025-01-12T14:02:00Z",
                    "status": "published",
                    "sha256": "f19f...92c1",
                },
                {
                    "id": "ver-2",
                    "version": "1.1.3",
                    "createdAt": "2024-12-20T10:12:00Z",
                    "status": "published",
                    "sha256": "a72c...1b2e",
                },
            ]

            library_items = [
                {
                    "id": "soft-1",
                    "name": "Baseliner Agent",
                    "type": "software",
                    "supportTier": "supported",
                    "deprecated": False,
                    "latestVersion": "1.2.0",
                    "versions": versions,
                },
                {
                    "id": "soft-2",
                    "name": "Endpoint Sensor",
                    "type": "software",
                    "supportTier": "community",
                    "deprecated": False,
                    "latestVersion": "2.8.1",
                    "versions": versions,
                },
                {
                    "id": "script-1",
                    "name": "Disk Health Snapshot",
                    "type": "script",
                    "supportTier": "supported",
                    "deprecated": False,
                    "latestVersion": "3.4.0",
                    "versions": versions,
                },
                {
                    "id": "script-2",
                    "name": "Policy Baseline Audit",
                    "type": "script",
                    "supportTier": "local",
                    "deprecated": True,
                    "latestVersion": "2.0.0",
                    "versions": versions,
                },
            ]
            for item in library_items:
                session.add(
                    CPLibraryItem(
                        id=item["id"],
                        name=item["name"],
                        type=item["type"],
                        support_tier=item["supportTier"],
                        deprecated=item["deprecated"],
                        latest_version=item["latestVersion"],
                        versions_json=item["versions"],
                    )
                )

            instances = [
                {
                    "id": "inst-001",
                    "slug": "northwind",
                    "customer": "Northwind Traders",
                    "environment": "prod",
                    "region": "us-east",
                    "health": "healthy",
                    "lastHeartbeat": "2025-02-08T15:04:00Z",
                    "channel": "stable",
                    "lastRevision": "rev-2025-02-08-01",
                    "syncStatus": "synced",
                    "frozen": False,
                    "tenantUrl": "https://northwind.baseliner.online",
                },
                {
                    "id": "inst-002",
                    "slug": "fabrikam",
                    "customer": "Fabrikam",
                    "environment": "prod",
                    "region": "eu-west",
                    "health": "degraded",
                    "lastHeartbeat": "2025-02-08T14:15:00Z",
                    "channel": "stable",
                    "lastRevision": "rev-2025-02-06-03",
                    "syncStatus": "pending",
                    "frozen": False,
                    "tenantUrl": "https://fabrikam.baseliner.online",
                },
                {
                    "id": "inst-003",
                    "slug": "contoso",
                    "customer": "Contoso",
                    "environment": "staging",
                    "region": "us-west",
                    "health": "offline",
                    "lastHeartbeat": "2025-02-07T03:41:00Z",
                    "channel": "beta",
                    "lastRevision": "rev-2025-02-04-02",
                    "syncStatus": "failed",
                    "frozen": True,
                    "tenantUrl": "https://contoso.baseliner.online",
                },
            ]

            for instance in instances:
                session.add(
                    CPInstance(
                        id=instance["id"],
                        slug=instance["slug"],
                        customer=instance["customer"],
                        environment=instance["environment"],
                        region=instance["region"],
                        health=instance["health"],
                        last_heartbeat=instance["lastHeartbeat"],
                        channel=instance["channel"],
                        last_revision=instance["lastRevision"],
                        sync_status=instance["syncStatus"],
                        frozen=instance["frozen"],
                        tenant_url=instance["tenantUrl"],
                        metrics_json={
                            "devices": 1240,
                            "policies": 38,
                            "runs24h": 512,
                            "failures24h": 9,
                        },
                        recent_events_json=[
                            {
                                "id": f"evt-{instance['id']}-1",
                                "message": "Feed sync applied",
                                "timestamp": "2025-02-08T15:05:00Z",
                                "type": "sync",
                            },
                            {
                                "id": f"evt-{instance['id']}-2",
                                "message": "Heartbeat received",
                                "timestamp": "2025-02-08T14:55:00Z",
                                "type": "heartbeat",
                            },
                        ],
                        feed_status_json={
                            "lastCheckedAt": "2025-02-08T15:05:00Z",
                            "lastAppliedRevision": instance["lastRevision"],
                            "lastError": "Signature verification failed"
                            if instance["syncStatus"] == "failed"
                            else None,
                        },
                        labels_json={},
                    )
                )

            session.add(
                CPNode(
                    id="node-001",
                    name="bootstrap-node",
                    address="127.0.0.1",
                    region="us-east",
                    status="active",
                    max_instances=50,
                    current_instances=len(instances),
                    last_heartbeat=_now(),
                    labels_json={"role": "bootstrap", "provider": "local"},
                )
            )
            session.add(
                CPNodeCapacitySnapshot(
                    id=str(uuid4()),
                    node_id="node-001",
                    timestamp=_now(),
                    cpu_allocatable_millicores=4000,
                    cpu_used_millicores=min(len(instances) * 300, 4000),
                    memory_allocatable_mb=8192,
                    memory_used_mb=min(len(instances) * 256, 8192),
                    disk_allocatable_gb=200,
                    disk_used_gb=min(len(instances) * 8, 200),
                    instance_count=len(instances),
                )
            )
            for instance in instances:
                session.add(
                    CPInstancePlacement(
                        instance_id=instance["id"],
                        node_id="node-001",
                        assigned_at=_now(),
                        status="assigned",
                    )
                )
            session.add(
                CPNodeEvent(
                    id=str(uuid4()),
                    node_id="node-001",
                    action="register",
                    reason="seeded bootstrap node",
                    timestamp=_now(),
                    metadata_json={"source": "seed"},
                )
            )

            scripts = [item for item in library_items if item["type"] == "script"]
            software = [item for item in library_items if item["type"] == "software"]
            revisions = [
                {
                    "revision": "rev-2025-02-08-01",
                    "channel": "stable",
                    "publishedAt": "2025-02-08T12:00:00Z",
                    "notes": "Security updates + script fixes",
                    "scriptsCount": 8,
                    "softwareCount": 12,
                    "status": "published",
                },
                {
                    "revision": "rev-2025-02-06-03",
                    "channel": "stable",
                    "publishedAt": "2025-02-06T09:40:00Z",
                    "notes": "New software bundle",
                    "scriptsCount": 6,
                    "softwareCount": 9,
                    "status": "published",
                },
                {
                    "revision": "rev-2025-02-04-02",
                    "channel": "beta",
                    "publishedAt": "2025-02-04T17:25:00Z",
                    "notes": "Beta channel refresh",
                    "scriptsCount": 10,
                    "softwareCount": 15,
                    "status": "published",
                },
            ]
            for rev in revisions:
                session.add(
                    CPFeedRevision(
                        revision=rev["revision"],
                        channel=rev["channel"],
                        published_at=rev["publishedAt"],
                        notes=rev["notes"],
                        scripts_count=rev["scriptsCount"],
                        software_count=rev["softwareCount"],
                        status=rev["status"],
                        signature="ed25519:89ab...12ff",
                        scripts_json=scripts,
                        software_json=software,
                        download_url="#",
                    )
                )

            for event in [
                {
                    "id": "audit-001",
                    "actor": "ops@baseliner.online",
                    "action": "instance.sync",
                    "instance_id": "inst-001",
                    "instance_name": "Northwind Traders",
                    "timestamp": "2025-02-08T15:05:00Z",
                    "metadata_json": {"channel": "stable", "revision": "rev-2025-02-08-01"},
                },
                {
                    "id": "audit-002",
                    "actor": "publisher@baseliner.online",
                    "action": "feed.publish",
                    "instance_id": None,
                    "instance_name": None,
                    "timestamp": "2025-02-08T12:00:00Z",
                    "metadata_json": {"channel": "stable", "revision": "rev-2025-02-08-01"},
                },
                {
                    "id": "audit-003",
                    "actor": "ops@baseliner.online",
                    "action": "instance.freeze",
                    "instance_id": "inst-003",
                    "instance_name": "Contoso",
                    "timestamp": "2025-02-07T03:42:00Z",
                    "metadata_json": {"reason": "Maintenance window"},
                },
            ]:
                session.add(CPAuditEvent(**event))  # type: ignore[arg-type]

            for user in [
                {
                    "id": "user-001",
                    "name": "Avery Woods",
                    "email": "avery@baseliner.online",
                    "role": "Superadmin",
                    "last_active": "2025-02-08T15:18:00Z",
                },
                {
                    "id": "user-002",
                    "name": "Jordan Lee",
                    "email": "jordan@baseliner.online",
                    "role": "Operator",
                    "last_active": "2025-02-08T13:02:00Z",
                },
                {
                    "id": "user-003",
                    "name": "Riley Chen",
                    "email": "riley@baseliner.online",
                    "role": "Viewer",
                    "last_active": "2025-02-08T09:44:00Z",
                },
            ]:
                session.add(CPUser(**user))

            session.add(CPApiToken(id="cp-token-1", label="ops-automation", created_at=_now()))

            for activity in [
                {
                    "id": "activity-001",
                    "type": "feed_publish",
                    "message": "Published stable revision rev-2025-02-08-01",
                    "timestamp": "2025-02-08T12:00:00Z",
                    "instance_id": None,
                    "revision": "rev-2025-02-08-01",
                    "channel": "stable",
                },
                {
                    "id": "activity-002",
                    "type": "instance_sync",
                    "message": "Northwind Traders synced to rev-2025-02-08-01",
                    "timestamp": "2025-02-08T15:05:00Z",
                    "instance_id": "inst-001",
                    "revision": None,
                    "channel": None,
                },
                {
                    "id": "activity-003",
                    "type": "instance_freeze",
                    "message": "Contoso instance frozen by operator",
                    "timestamp": "2025-02-07T03:42:00Z",
                    "instance_id": "inst-003",
                    "revision": None,
                    "channel": None,
                },
            ]:
                session.add(CPActivity(**activity))

    def ensure_access_control_foundation(self) -> None:
        now = _now()
        with self.db.session() as session:
            self._purge_seed_users(session)
            provider_org = session.get(CPOrg, "org-provider")
            if provider_org is None:
                provider_org = CPOrg(
                    id="org-provider",
                    name="Baseliner Provider",
                    org_type="provider",
                    status="active",
                    created_at=now,
                )
                session.add(provider_org)

            partner_org = session.get(CPOrg, "org-default-partner")
            if partner_org is None:
                partner_org = CPOrg(
                    id="org-default-partner",
                    name="Default Partner",
                    org_type="partner",
                    status="active",
                    created_at=now,
                )
                session.add(partner_org)

            for org_id, defaults in {
                "org-provider": {
                    "max_instances": 100000,
                    "max_managed_customers": 100000,
                    "allow_instance_provisioning": True,
                    "allow_compliance_reporting": True,
                    "allow_shared_instance_mode": True,
                    "allow_advanced_support_controls": True,
                },
                "org-default-partner": {
                    "max_instances": 200,
                    "max_managed_customers": 500,
                    "allow_instance_provisioning": True,
                    "allow_compliance_reporting": True,
                    "allow_shared_instance_mode": True,
                    "allow_advanced_support_controls": False,
                },
            }.items():
                entitlement = session.get(CPEntitlement, org_id)
                if entitlement is None:
                    session.add(
                        CPEntitlement(
                            org_id=org_id,
                            max_instances=defaults["max_instances"],
                            max_managed_customers=defaults["max_managed_customers"],
                            allow_instance_provisioning=defaults["allow_instance_provisioning"],
                            allow_compliance_reporting=defaults["allow_compliance_reporting"],
                            allow_shared_instance_mode=defaults["allow_shared_instance_mode"],
                            allow_advanced_support_controls=defaults[
                                "allow_advanced_support_controls"
                            ],
                            updated_at=now,
                        )
                    )

            users = session.scalars(select(CPUser)).all()
            for user in users:
                existing = session.scalars(
                    select(CPOrgMembership).where(
                        CPOrgMembership.org_id == "org-provider",
                        CPOrgMembership.user_email == user.email,
                        CPOrgMembership.status == "active",
                    )
                ).first()
                if existing is not None:
                    continue
                role = "provider_viewer"
                if user.role == "Superadmin":
                    role = "provider_superadmin"
                elif user.role == "Operator":
                    role = "provider_support"
                session.add(
                    CPOrgMembership(
                        id=f"orgm-{uuid4().hex[:8]}",
                        org_id="org-provider",
                        user_email=user.email.strip().lower(),
                        role=role,
                        status="active",
                        created_at=now,
                    )
                )

            instances = session.scalars(select(CPInstance)).all()
            for row in instances:
                customer_org_id = f"org-customer-{row.slug}".replace("_", "-")
                customer_org = session.get(CPOrg, customer_org_id)
                if customer_org is None:
                    customer_org = CPOrg(
                        id=customer_org_id,
                        name=f"{row.customer} Customer Org",
                        org_type="customer",
                        status="active",
                        created_at=now,
                    )
                    session.add(customer_org)
                if session.get(CPEntitlement, customer_org_id) is None:
                    session.add(
                        CPEntitlement(
                            org_id=customer_org_id,
                            max_instances=1,
                            max_managed_customers=0,
                            allow_instance_provisioning=False,
                            allow_compliance_reporting=True,
                            allow_shared_instance_mode=False,
                            allow_advanced_support_controls=False,
                            updated_at=now,
                        )
                    )
                access = session.get(CPInstanceAccess, row.id)
                if access is None:
                    managed_partner = (
                        "org-default-partner"
                        if self._normalize_environment(row.environment) == "dev"
                        else None
                    )
                    session.add(
                        CPInstanceAccess(
                            instance_id=row.id,
                            owner_customer_org_id=customer_org_id,
                            managed_by_partner_org_id=managed_partner,
                            updated_at=now,
                        )
                    )

    def _purge_seed_users(self, session) -> None:
        users = session.scalars(select(CPUser)).all()
        for user in users:
            email = (user.email or "").strip().lower()
            if user.id in self._seed_user_ids or email in self._seed_user_emails:
                session.delete(user)
                memberships = session.scalars(
                    select(CPOrgMembership).where(CPOrgMembership.user_email == email)
                ).all()
                for membership in memberships:
                    session.delete(membership)

    @staticmethod
    def _display_role(raw_role: str) -> Literal["Superadmin", "Operator", "Viewer"]:
        normalized = (raw_role or "").strip().lower()
        if normalized in {
            "superadmin",
            "provider_superadmin",
            "customer_admin",
            "partner_admin",
        }:
            return "Superadmin"
        if normalized in {
            "operator",
            "provider_support",
            "customer_operator",
            "partner_operator",
        }:
            return "Operator"
        return "Viewer"

    @staticmethod
    def _membership_role_for_user_role(
        raw_role: str,
    ) -> Literal["provider_superadmin", "provider_support", "provider_viewer"]:
        normalized = (raw_role or "").strip().lower()
        if normalized == "superadmin":
            return "provider_superadmin"
        if normalized == "operator":
            return "provider_support"
        return "provider_viewer"

    def resolve_access_principal(
        self,
        *,
        actor: str,
        email: str | None,
        via_admin_key: bool,
    ) -> AccessPrincipal:
        now_actor = (actor or "operator@local").strip() or "operator@local"
        normalized_email = (email or "").strip().lower()
        if via_admin_key:
            return AccessPrincipal(
                actor=now_actor,
                email=normalized_email or "admin-key@local",
                role="provider_superadmin",
                org_id="org-provider",
                org_type="provider",
                via_admin_key=True,
            )
        with self.lock:
            with self.db.session() as session:
                membership = None
                if normalized_email:
                    membership = session.scalars(
                        select(CPOrgMembership)
                        .where(
                            CPOrgMembership.user_email == normalized_email,
                            CPOrgMembership.status == "active",
                        )
                        .order_by(CPOrgMembership.created_at.asc())
                    ).first()
                if membership is None:
                    if not normalized_email:
                        return AccessPrincipal(
                            actor=now_actor,
                            email=now_actor,
                            role="provider_viewer",
                            org_id="org-provider",
                            org_type="provider",
                        )
                    user = session.scalars(
                        select(CPUser).where(CPUser.email == normalized_email)
                    ).first()
                    if user is None:
                        base_name = normalized_email.split("@", 1)[0].replace(".", " ").strip()
                        display_name = " ".join(piece.capitalize() for piece in base_name.split())
                        if not display_name:
                            display_name = normalized_email
                        user = CPUser(
                            id=f"user-{uuid4().hex[:10]}",
                            name=display_name,
                            email=normalized_email,
                            role="Viewer",
                            last_active=_now(),
                        )
                        session.add(user)
                    membership = CPOrgMembership(
                        id=f"orgm-{uuid4().hex[:8]}",
                        org_id="org-provider",
                        user_email=normalized_email,
                        role="provider_viewer",
                        status="active",
                        created_at=_now(),
                    )
                    session.add(membership)
                user = None
                if normalized_email:
                    user = session.scalars(
                        select(CPUser).where(CPUser.email == normalized_email)
                    ).first()
                    if user is not None:
                        user.last_active = _now()
                org = session.get(CPOrg, membership.org_id)
                return AccessPrincipal(
                    actor=now_actor,
                    email=normalized_email or now_actor,
                    role=membership.role,
                    org_id=membership.org_id,
                    org_type=(org.org_type if org is not None else "provider"),
                )

    @staticmethod
    def _last_sync_at(row: CPInstance) -> str | None:
        for event in row.recent_events_json or []:
            if not isinstance(event, dict):
                continue
            if event.get("type") != "sync":
                continue
            timestamp = event.get("timestamp")
            if isinstance(timestamp, str) and timestamp.strip():
                return timestamp
        return None

    @staticmethod
    def _keycloak_enabled(row: CPInstance) -> bool:
        labels = row.labels_json or {}
        enabled = str(labels.get("auth.oidc.enabled", "")).strip().lower()
        return enabled in {"1", "true", "yes", "on"}

    def _instance_summary(
        self, row: CPInstance, database_status: str | None = None
    ) -> InstanceSummary:
        return InstanceSummary(
            id=row.id,
            slug=row.slug,
            customer=row.customer,
            environment=self._normalize_environment(row.environment),
            region=row.region,
            health=row.health,
            lastHeartbeat=row.last_heartbeat,
            channel=row.channel,
            lastRevision=row.last_revision,
            syncStatus=_normalize_sync_status(row.sync_status),  # type: ignore[arg-type]
            frozen=row.frozen,
            tenantUrl=row.tenant_url,
            labels=dict(row.labels_json or {}),
            lastSyncAt=self._last_sync_at(row),
            keycloakEnabled=self._keycloak_enabled(row),
            databaseStatus=(database_status or "unknown"),  # type: ignore[arg-type]
        )

    def _org_entitlement(self, session, org_id: str) -> CPEntitlement | None:
        return session.get(CPEntitlement, org_id)

    def _has_support_grant(
        self,
        session,
        *,
        customer_org_id: str,
        instance_id: str,
        capability: str,
    ) -> bool:
        now_dt = datetime.now(tz=UTC)
        grants = session.scalars(
            select(CPSupportGrant).where(
                CPSupportGrant.customer_org_id == customer_org_id,
                CPSupportGrant.instance_id == instance_id,
                CPSupportGrant.status == "approved",
            )
        ).all()
        for grant in grants:
            try:
                starts_at = _to_dt(grant.starts_at)
                expires_at = _to_dt(grant.expires_at)
            except ValueError:
                continue
            if starts_at > now_dt or expires_at <= now_dt:
                continue
            grant_caps = {str(item).strip() for item in (grant.capabilities_json or [])}
            if "all" in grant_caps or capability in grant_caps:
                return True
        return False

    def _can_access_instance(
        self,
        session,
        *,
        principal: AccessPrincipal | None,
        row: CPInstance,
        capability: str,
    ) -> bool:
        if principal is None:
            return True

        access = session.get(CPInstanceAccess, row.id)
        if access is None:
            return False

        if principal.org_type == "customer":
            if access.owner_customer_org_id != principal.org_id:
                return False
            if capability == "manage_instance":
                return principal.role in {"customer_owner", "customer_admin"}
            return capability in {"view_instance", "view_reporting", "view_database"}

        if principal.org_type == "partner":
            if access.managed_by_partner_org_id != principal.org_id:
                return False
            entitlement = self._org_entitlement(session, principal.org_id)
            if capability == "provision_instances":
                return bool(entitlement and entitlement.allow_instance_provisioning)
            if capability == "view_reporting":
                return bool(entitlement and entitlement.allow_compliance_reporting)
            if capability == "manage_instance":
                return principal.role in {"partner_admin", "partner_operator"}
            return capability in {"view_instance", "view_database"}

        if principal.org_type == "provider":
            if capability == "view_instance":
                return True
            # Provider access must be customer-approved in prod.
            environment = self._normalize_environment(row.environment)
            if environment == "dev":
                return True
            return self._has_support_grant(
                session,
                customer_org_id=access.owner_customer_org_id,
                instance_id=row.id,
                capability=capability,
            )
        return False

    @staticmethod
    def _normalize_environment(environment: str) -> str:
        normalized = environment.strip().lower()
        if normalized in {"prod", "production", "live"}:
            return "prod"
        if normalized in {"dev", "development", "staging", "stage", "test"}:
            return "dev"
        return normalized or "prod"

    def _instance_detail(
        self, row: CPInstance, database_status: str | None = None
    ) -> InstanceDetail:
        return InstanceDetail(
            **self._instance_summary(row, database_status=database_status).model_dump(),
            metrics=InstanceMetrics.model_validate(row.metrics_json),
            recentEvents=[InstanceEvent.model_validate(event) for event in row.recent_events_json],
            feedStatus=InstanceFeedStatus.model_validate(row.feed_status_json),
        )

    @staticmethod
    def _cache_hit_ratio(blks_hit: int | None, blks_read: int | None) -> float | None:
        if blks_hit is None or blks_read is None:
            return None
        denom = blks_hit + blks_read
        if denom <= 0:
            return None
        return round(blks_hit / denom, 4)

    def _instance_database_stats(
        self, row: CPInstanceDatabase, slug: str | None
    ) -> InstanceDatabaseStats:
        return InstanceDatabaseStats(
            instanceId=row.instance_id,
            slug=slug or "",
            databaseName=row.database_name,
            databaseUser=row.database_user,
            databaseHost=row.database_host,
            databasePort=row.database_port,
            status=row.status,  # type: ignore[arg-type]
            lastCheckedAt=row.last_checked_at,
            lastError=row.last_error,
            sizeBytes=row.size_bytes,
            numBackends=row.num_backends,
            xactCommit=row.xact_commit,
            xactRollback=row.xact_rollback,
            blksRead=row.blks_read,
            blksHit=row.blks_hit,
            deadlocks=row.deadlocks,
            statsReset=row.stats_reset,
            cacheHitRatio=self._cache_hit_ratio(row.blks_hit, row.blks_read),
        )

    @staticmethod
    def _pg_admin_dsn() -> str | None:
        admin_url = (
            os.getenv("CONTROL_K8S_DATABASE_ADMIN_URL") or os.getenv("CONTROL_DATABASE_URL") or ""
        ).strip()
        if not admin_url:
            return None
        return admin_url.replace("postgresql+psycopg://", "postgresql://", 1)

    @staticmethod
    def _mark_db_unknown(row: CPInstanceDatabase, reason: str, checked_at: str) -> None:
        row.status = "unknown"
        row.last_checked_at = checked_at
        row.last_error = reason
        row.size_bytes = None
        row.num_backends = None
        row.xact_commit = None
        row.xact_rollback = None
        row.blks_read = None
        row.blks_hit = None
        row.deadlocks = None
        row.stats_reset = None

    def _refresh_database_stats(self, session) -> str:
        checked_at = _now()
        rows = session.scalars(select(CPInstanceDatabase)).all()
        if not rows:
            return checked_at
        admin_dsn = self._pg_admin_dsn()
        if not admin_dsn:
            for row in rows:
                self._mark_db_unknown(
                    row, "CONTROL_K8S_DATABASE_ADMIN_URL not configured", checked_at
                )
            return checked_at

        names = [row.database_name for row in rows]
        stats_by_name: dict[str, dict[str, int | str | None]] = {}
        try:
            with psycopg.connect(admin_dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT d.datname,
                               pg_database_size(d.datname) AS size_bytes,
                               s.numbackends,
                               s.xact_commit,
                               s.xact_rollback,
                               s.blks_read,
                               s.blks_hit,
                               s.deadlocks,
                               s.stats_reset
                        FROM pg_database d
                        LEFT JOIN pg_stat_database s ON s.datname = d.datname
                        WHERE d.datname = ANY(%s)
                        """,
                        (names,),
                    )
                    for (
                        datname,
                        size_bytes,
                        numbackends,
                        xact_commit,
                        xact_rollback,
                        blks_read,
                        blks_hit,
                        deadlocks,
                        stats_reset,
                    ) in cur.fetchall():
                        stats_by_name[str(datname)] = {
                            "size_bytes": int(size_bytes) if size_bytes is not None else None,
                            "num_backends": int(numbackends) if numbackends is not None else None,
                            "xact_commit": int(xact_commit) if xact_commit is not None else None,
                            "xact_rollback": int(xact_rollback)
                            if xact_rollback is not None
                            else None,
                            "blks_read": int(blks_read) if blks_read is not None else None,
                            "blks_hit": int(blks_hit) if blks_hit is not None else None,
                            "deadlocks": int(deadlocks) if deadlocks is not None else None,
                            "stats_reset": (
                                stats_reset.isoformat().replace("+00:00", "Z")
                                if stats_reset is not None
                                else None
                            ),
                        }
        except Exception as exc:
            for row in rows:
                self._mark_db_unknown(row, str(exc), checked_at)
            return checked_at

        for row in rows:
            stats = stats_by_name.get(row.database_name)
            row.last_checked_at = checked_at
            if stats is None:
                row.status = "offline"
                row.last_error = "database not found"
                row.size_bytes = None
                row.num_backends = None
                row.xact_commit = None
                row.xact_rollback = None
                row.blks_read = None
                row.blks_hit = None
                row.deadlocks = None
                row.stats_reset = None
                continue
            row.status = "healthy"
            row.last_error = None
            row.size_bytes = stats["size_bytes"]  # type: ignore[assignment]
            row.num_backends = stats["num_backends"]  # type: ignore[assignment]
            row.xact_commit = stats["xact_commit"]  # type: ignore[assignment]
            row.xact_rollback = stats["xact_rollback"]  # type: ignore[assignment]
            row.blks_read = stats["blks_read"]  # type: ignore[assignment]
            row.blks_hit = stats["blks_hit"]  # type: ignore[assignment]
            row.deadlocks = stats["deadlocks"]  # type: ignore[assignment]
            row.stats_reset = stats["stats_reset"]  # type: ignore[assignment]
        return checked_at

    @staticmethod
    def _library_version_id(item_id: str, version: str) -> str:
        return f"{item_id}:{version}"

    def _software_validation_by_version_id(
        self, session, item_id: str
    ) -> dict[str, CPLibrarySoftwareValidation]:
        rows = session.scalars(
            select(CPLibrarySoftwareValidation).where(
                CPLibrarySoftwareValidation.software_item_id == item_id
            )
        ).all()
        return {row.software_version_id: row for row in rows}

    def _ensure_software_validation_record(
        self, session, *, item_id: str, version: str
    ) -> CPLibrarySoftwareValidation:
        version_id = self._library_version_id(item_id, version)
        row = session.scalars(
            select(CPLibrarySoftwareValidation).where(
                CPLibrarySoftwareValidation.software_version_id == version_id
            )
        ).first()
        if row is not None:
            return row
        now = _now()
        row = CPLibrarySoftwareValidation(
            id=str(uuid4()),
            software_item_id=item_id,
            software_version_id=version_id,
            status="pending",
            validation_profile=None,
            decision_summary=None,
            decided_by=None,
            decided_at=None,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        session.flush()
        return row

    def _library_item(self, session, row: CPLibraryItem) -> LibraryItem:
        validation_by_version_id: dict[str, CPLibrarySoftwareValidation] = {}
        if row.type == "software":
            validation_by_version_id = self._software_validation_by_version_id(session, row.id)
        pinned_latest = str(row.latest_version or "").strip()
        semver_shadowed_latest = (
            row.type == "software"
            and pinned_latest
            and pinned_latest.lower() != "latest"
            and not any(
                str(entry.get("version", "")).strip() == pinned_latest
                for entry in (row.versions_json or [])
            )
        )
        versions: list[LibraryVersion] = []
        for item in row.versions_json:
            normalized_item = dict(item)
            raw_version = str(normalized_item.get("version", "")).strip()
            display_version = raw_version
            validation_candidates = [raw_version]
            if semver_shadowed_latest and raw_version.lower() == "latest":
                display_version = pinned_latest
                normalized_item["version"] = display_version
                normalized_item["id"] = self._library_version_id(row.id, display_version)
                validation_candidates = [display_version, raw_version]

            parsed = LibraryVersion.model_validate(normalized_item)
            if row.type == "software":
                validation = None
                for candidate in validation_candidates:
                    candidate_id = self._library_version_id(row.id, candidate)
                    validation = validation_by_version_id.get(candidate_id)
                    if validation is not None:
                        break
                parsed.validationStatus = (
                    str(validation.status) if validation is not None else "pending"
                )
                parsed.validationProfile = (
                    str(validation.validation_profile)
                    if validation is not None and validation.validation_profile
                    else None
                )
                parsed.validatedAt = (
                    str(validation.decided_at)
                    if validation is not None and validation.decided_at
                    else None
                )
                parsed.validatedBy = (
                    str(validation.decided_by)
                    if validation is not None and validation.decided_by
                    else None
                )
                parsed.validationSummary = (
                    str(validation.decision_summary)
                    if validation is not None and validation.decision_summary
                    else None
                )
            versions.append(parsed)
        latest = next((item for item in versions if item.version == row.latest_version), None)
        metadata = {}
        if versions:
            raw_latest = next(
                (item for item in row.versions_json if item.get("version") == row.latest_version),
                None,
            )
            if isinstance(raw_latest, dict):
                metadata = raw_latest
        return LibraryItem(
            id=row.id,
            name=row.name,
            type=row.type,
            supportTier=row.support_tier,
            deprecated=row.deprecated,
            latestVersion=row.latest_version,
            versions=versions,
            description=(row.versions_json[-1].get("description") if row.versions_json else None),
            tags=(
                [str(tag) for tag in row.versions_json[-1].get("tags", [])]
                if row.versions_json and isinstance(row.versions_json[-1].get("tags"), list)
                else []
            ),
            latestStatus=(latest.status if latest else None),
            latestSha256=(str(metadata.get("sha256")) if metadata.get("sha256") else None),
        )

    def _normalize_legacy_latest_seed(self, session, row: CPLibraryItem) -> None:
        if row.type != "software":
            return
        versions_json = row.versions_json or []
        if not versions_json:
            return
        pinned_latest = self._extract_text(row.latest_version)
        if pinned_latest is None or pinned_latest.lower() == "latest":
            return
        if any(str(entry.get("version", "")).strip() == pinned_latest for entry in versions_json):
            return
        legacy_index = next(
            (
                idx
                for idx, entry in enumerate(versions_json)
                if str(entry.get("version", "")).strip().lower() == "latest"
            ),
            None,
        )
        if legacy_index is None:
            return

        migrated_versions = [dict(entry) for entry in versions_json]
        migrated_entry = dict(migrated_versions[legacy_index])
        migrated_entry["version"] = pinned_latest
        migrated_entry["id"] = self._library_version_id(row.id, pinned_latest)
        migrated_versions[legacy_index] = migrated_entry
        row.versions_json = migrated_versions

        legacy_version_id = self._library_version_id(row.id, "latest")
        pinned_version_id = self._library_version_id(row.id, pinned_latest)
        validations = session.scalars(
            select(CPLibrarySoftwareValidation).where(
                CPLibrarySoftwareValidation.software_item_id == row.id,
                CPLibrarySoftwareValidation.software_version_id.in_(
                    [legacy_version_id, pinned_version_id]
                ),
            )
        ).all()
        legacy_validation = next(
            (entry for entry in validations if entry.software_version_id == legacy_version_id),
            None,
        )
        pinned_validation = next(
            (entry for entry in validations if entry.software_version_id == pinned_version_id),
            None,
        )
        if legacy_validation is not None and pinned_validation is None:
            legacy_validation.software_version_id = pinned_version_id
            legacy_validation.updated_at = _now()

    def _revision_detail(self, row: CPFeedRevision) -> FeedRevisionDetail:
        return FeedRevisionDetail(
            revision=row.revision,
            channel=row.channel,
            publishedAt=row.published_at,
            notes=row.notes,
            scriptsCount=row.scripts_count,
            softwareCount=row.software_count,
            status=row.status,
            signature=row.signature,
            scripts=[LibraryItem.model_validate(item) for item in row.scripts_json],
            software=[LibraryItem.model_validate(item) for item in row.software_json],
            downloadUrl=row.download_url,
        )

    @staticmethod
    def _capacity_snapshot(row: CPNodeCapacitySnapshot) -> NodeCapacitySnapshot:
        return NodeCapacitySnapshot(
            id=row.id,
            nodeId=row.node_id,
            timestamp=row.timestamp,
            cpuAllocatableMillicores=row.cpu_allocatable_millicores,
            cpuUsedMillicores=row.cpu_used_millicores,
            memoryAllocatableMb=row.memory_allocatable_mb,
            memoryUsedMb=row.memory_used_mb,
            diskAllocatableGb=row.disk_allocatable_gb,
            diskUsedGb=row.disk_used_gb,
            instanceCount=row.instance_count,
        )

    def _latest_capacity_snapshot(self, session, node_id: str) -> NodeCapacitySnapshot | None:
        row = session.scalars(
            select(CPNodeCapacitySnapshot)
            .where(CPNodeCapacitySnapshot.node_id == node_id)
            .order_by(CPNodeCapacitySnapshot.timestamp.desc())
        ).first()
        if row is None:
            return None
        return self._capacity_snapshot(row)

    def _node_summary(
        self, row: CPNode, latest_capacity: NodeCapacitySnapshot | None
    ) -> NodeSummary:
        return NodeSummary(
            id=row.id,
            name=row.name,
            address=row.address,
            region=row.region,
            status=row.status,
            maxInstances=row.max_instances,
            currentInstances=row.current_instances,
            lastHeartbeat=row.last_heartbeat,
            latestCapacity=latest_capacity,
        )

    def _node_detail(self, session, row: CPNode) -> NodeDetail:
        latest = self._latest_capacity_snapshot(session, row.id)
        snapshots = session.scalars(
            select(CPNodeCapacitySnapshot)
            .where(CPNodeCapacitySnapshot.node_id == row.id)
            .order_by(CPNodeCapacitySnapshot.timestamp.desc())
            .limit(20)
        ).all()
        return NodeDetail(
            **self._node_summary(row, latest_capacity=latest).model_dump(),
            labels=dict(row.labels_json),
            capacitySnapshots=[self._capacity_snapshot(item) for item in snapshots],
        )

    def _node_is_stale(self, row: CPNode, now: datetime) -> bool:
        if row.status in {"decommissioned", "offline"}:
            return False
        try:
            heartbeat_at = _parse_timestamp(row.last_heartbeat)
        except ValueError:
            return True
        age_seconds = (now - heartbeat_at).total_seconds()
        return age_seconds >= self.node_stale_heartbeat_seconds

    def _refresh_stale_node_statuses(self, session) -> None:
        now = datetime.now(tz=UTC)
        for row in session.scalars(select(CPNode)).all():
            if self._node_is_stale(row, now):
                row.status = "offline"
                session.add(
                    CPNodeEvent(
                        id=str(uuid4()),
                        node_id=row.id,
                        action="offline",
                        reason=(f"heartbeat stale (>{self.node_stale_heartbeat_seconds}s)"),
                        timestamp=_now(),
                        metadata_json={"last_heartbeat": row.last_heartbeat},
                    )
                )

    def _has_schedulable_capacity(self, row: CPNode) -> bool:
        post_assign = row.current_instances + 1
        return post_assign <= max(0, row.max_instances - self.placement_headroom_slots)

    def _provisioning_job(self, row: CPProvisioningJob) -> ProvisioningJob:
        request_data = dict(row.request_json or {})
        dns_status: Literal["ok", "error", "skipped"] | None = None
        readiness_status: Literal["ok", "error", "skipped"] | None = None
        verification_summary: str | None = None
        for raw_line in list(row.logs_json or []):
            if not raw_line.startswith("STEP|"):
                continue
            parts = {}
            for token in raw_line.split("|")[1:]:
                if "=" not in token:
                    continue
                key, value = token.split("=", 1)
                parts[key] = value
            name = parts.get("name", "")
            status = parts.get("status", "")
            message = parts.get("msg", "")
            if name in {"dns_upsert", "dns_destroy"}:
                dns_status = "error" if status == "error" else "ok"
            if name == "verify_endpoints":
                if status == "error":
                    readiness_status = "error"
                elif status == "ok":
                    readiness_status = "skipped" if "skipped endpoint checks" in message else "ok"
                if message:
                    verification_summary = message
            if name == "readiness_gate":
                if status == "error":
                    readiness_status = "error"
                elif status == "ok":
                    readiness_status = "ok"
                if message:
                    verification_summary = message
        if row.dry_run:
            dns_status = dns_status or "skipped"
            readiness_status = readiness_status or "skipped"
        return ProvisioningJob(
            id=row.id,
            slug=row.slug,
            profile=str(request_data.get("profile", "standard") or "standard"),
            status=row.status,
            createdAt=row.created_at,
            startedAt=row.started_at,
            finishedAt=row.finished_at,
            nodeId=row.node_id,
            instanceId=row.instance_id,
            tenantUrl=row.tenant_url,
            dryRun=row.dry_run,
            idempotencyKey=row.idempotency_key,
            cancelRequested=row.cancel_requested,
            logs=list(row.logs_json),
            error=row.error,
            dnsStatus=dns_status,
            readinessStatus=readiness_status,
            readinessPolicy=(str(request_data.get("readiness_policy", "")).strip() or None),
            verificationSummary=verification_summary,
        )

    @staticmethod
    def _is_transient_provision_error(error: str | None) -> bool:
        if not error:
            return False
        message = error.lower()
        transient_markers = (
            "timeout",
            "temporar",
            "connection reset",
            "connection refused",
            "tls handshake",
            "i/o timeout",
            "service unavailable",
            "too many requests",
            "429",
            "502",
            "503",
            "504",
        )
        return any(marker in message for marker in transient_markers)

    @staticmethod
    def _persist_job_steps(session, job_id: str, steps: list[dict[str, str]]) -> None:
        for ordinal, step in enumerate(steps, start=1):
            session.add(
                CPProvisioningJobStep(
                    id=str(uuid4()),
                    job_id=job_id,
                    ordinal=ordinal,
                    name=step.get("name", "unknown"),
                    status=step.get("status", "running"),
                    message=step.get("message", ""),
                    timestamp=step.get("timestamp", _now()),
                )
            )

    @staticmethod
    def _format_steps(steps: list[dict[str, str]] | None) -> list[str]:
        if not steps:
            return []
        lines: list[str] = []
        for step in steps:
            lines.append(
                "STEP|name={name}|status={status}|ts={timestamp}|msg={message}".format(
                    name=step.get("name", "unknown"),
                    status=step.get("status", "unknown"),
                    timestamp=step.get("timestamp", ""),
                    message=step.get("message", ""),
                )
            )
        return lines

    def _rollout_config_row(self, session) -> CPRolloutConfig:
        row = session.get(CPRolloutConfig, "default")
        if row is not None:
            return row
        row = CPRolloutConfig(
            id="default",
            stable_api_image=(os.getenv("CONTROL_K8S_INSTANCE_IMAGE_STABLE") or "").strip(),
            stable_ui_image=(os.getenv("CONTROL_K8S_UI_IMAGE_STABLE") or "").strip(),
            beta_api_image=(os.getenv("CONTROL_K8S_INSTANCE_IMAGE_BETA") or "").strip(),
            beta_ui_image=(os.getenv("CONTROL_K8S_UI_IMAGE_BETA") or "").strip(),
            updated_at=_now(),
        )
        session.add(row)
        return row

    @staticmethod
    def _rollout_config_model(row: CPRolloutConfig) -> RolloutConfig:
        return RolloutConfig(
            stable=RolloutImages(apiImage=row.stable_api_image, uiImage=row.stable_ui_image),
            beta=RolloutImages(apiImage=row.beta_api_image, uiImage=row.beta_ui_image),
            updatedAt=row.updated_at,
        )

    def get_rollout_config(self) -> RolloutConfig:
        with self.db.session() as session:
            row = self._rollout_config_row(session)
            return self._rollout_config_model(row)

    def update_rollout_config(
        self,
        stable_api_image: str,
        stable_ui_image: str,
        beta_api_image: str,
        beta_ui_image: str,
    ) -> RolloutConfig:
        with self.lock:
            with self.db.session() as session:
                row = self._rollout_config_row(session)
                row.stable_api_image = stable_api_image.strip()
                row.stable_ui_image = stable_ui_image.strip()
                row.beta_api_image = beta_api_image.strip()
                row.beta_ui_image = beta_ui_image.strip()
                row.updated_at = _now()
                return self._rollout_config_model(row)

    def _effective_images_for_channel(self, session, channel: str) -> tuple[str | None, str | None]:
        row = self._rollout_config_row(session)
        normalized = channel.strip().lower()
        if normalized == "beta":
            api = row.beta_api_image or None
            ui = row.beta_ui_image or None
            return api, ui
        if normalized == "stable":
            api = row.stable_api_image or None
            ui = row.stable_ui_image or None
            return api, ui
        return None, None

    def dashboard_metrics(self) -> DashboardMetrics:
        with self.db.session() as session:
            items = session.scalars(select(CPInstance)).all()
        return DashboardMetrics(
            totalInstances=len(items),
            healthyInstances=len([i for i in items if i.health == "healthy"]),
            offlineInstances=len([i for i in items if i.health == "offline"]),
            outOfDateFeed=len(
                [i for i in items if _normalize_sync_status(i.sync_status) in {"pending", "failed"}]
            ),
            syncFailures24h=len(
                [i for i in items if _normalize_sync_status(i.sync_status) == "failed"]
            ),
        )

    def list_instance_databases(self, refresh: bool = True) -> list[InstanceDatabaseStats]:
        with self.db.session() as session:
            if refresh:
                self._refresh_database_stats(session)
            rows = session.scalars(
                select(CPInstanceDatabase).order_by(CPInstanceDatabase.database_name.asc())
            ).all()
            slug_rows = session.execute(select(CPInstance.id, CPInstance.slug)).all()
            slug_by_instance = {instance_id: slug for instance_id, slug in slug_rows}
        return [
            self._instance_database_stats(row, slug=slug_by_instance.get(row.instance_id))
            for row in rows
        ]

    def database_overview(self, refresh: bool = True) -> DatabaseOverview:
        with self.db.session() as session:
            checked_at = _now()
            if refresh:
                checked_at = self._refresh_database_stats(session)
            rows = session.scalars(select(CPInstanceDatabase)).all()
        healthy = len([row for row in rows if row.status == "healthy"])
        degraded = len([row for row in rows if row.status == "degraded"])
        offline = len([row for row in rows if row.status == "offline"])
        unknown = len([row for row in rows if row.status == "unknown"])
        total_size_bytes = sum((row.size_bytes or 0) for row in rows)
        return DatabaseOverview(
            totalDatabases=len(rows),
            healthyDatabases=healthy,
            degradedDatabases=degraded,
            offlineDatabases=offline,
            unknownDatabases=unknown,
            totalSizeBytes=total_size_bytes,
            checkedAt=checked_at,
        )

    def dashboard_alerts(self) -> list[AlertItem]:
        with self.db.session() as session:
            self._refresh_stale_node_statuses(session)
            items = session.scalars(select(CPInstance)).all()
            preflight = self._build_preflight_result(
                session=session, region=self.bootstrap_node_region, preferred_node_id=None
            )
            latest_dns_error = session.scalars(
                select(CPProvisioningJobStep)
                .where(CPProvisioningJobStep.name.in_(("dns_upsert", "dns_destroy")))
                .where(CPProvisioningJobStep.status == "error")
                .order_by(CPProvisioningJobStep.timestamp.desc())
            ).first()
        alerts: list[AlertItem] = []
        if not preflight.schedulable:
            summary = "; ".join(preflight.reasons) if preflight.reasons else "no schedulable nodes"
            alerts.append(
                AlertItem(
                    id="alert-preflight-capacity",
                    severity="critical",
                    message=f"Provision preflight unschedulable: {summary}",
                    instanceId=None,
                )
            )
        if latest_dns_error is not None:
            alerts.append(
                AlertItem(
                    id="alert-dns-hook-error",
                    severity="warning",
                    message=f"DNS lifecycle error: {latest_dns_error.message}",
                    instanceId=None,
                )
            )
        for item in items:
            if item.health == "offline":
                alerts.append(
                    AlertItem(
                        id=f"alert-{item.id}",
                        severity="critical",
                        message=f"{item.customer} instance offline",
                        instanceId=item.id,
                    )
                )
            elif _normalize_sync_status(item.sync_status) == "pending":
                alerts.append(
                    AlertItem(
                        id=f"alert-sync-{item.id}",
                        severity="warning",
                        message=f"{item.customer} feed sync pending",
                        instanceId=item.id,
                    )
                )
        return alerts

    @property
    def activities(self) -> list[ActivityItem]:
        with self.db.session() as session:
            rows = session.scalars(select(CPActivity).order_by(CPActivity.timestamp.desc())).all()
        return [
            ActivityItem(
                id=row.id,
                type=row.type,
                message=row.message,
                timestamp=row.timestamp,
                instanceId=row.instance_id,
                revision=row.revision,
                channel=row.channel,
            )
            for row in rows
        ]

    @property
    def api_tokens(self) -> list[ApiTokenInfo]:
        with self.db.session() as session:
            rows = session.scalars(select(CPApiToken).order_by(CPApiToken.created_at.desc())).all()
        return [ApiTokenInfo(id=row.id, label=row.label, createdAt=row.created_at) for row in rows]

    @property
    def users(self) -> dict[str, UserAccount]:
        with self.db.session() as session:
            self._purge_seed_users(session)
            rows = session.scalars(select(CPUser)).all()
            by_email = {(row.email or "").strip().lower(): row for row in rows}
            memberships = session.scalars(
                select(CPOrgMembership).where(CPOrgMembership.status == "active")
            ).all()
            org_ids = {membership.org_id for membership in memberships}
            org_by_id = (
                {
                    org.id: org
                    for org in session.scalars(select(CPOrg).where(CPOrg.id.in_(org_ids))).all()
                }
                if org_ids
                else {}
            )

        users: dict[str, UserAccount] = {}
        for membership in memberships:
            email = (membership.user_email or "").strip().lower()
            user_row = by_email.get(email)
            org = org_by_id.get(membership.org_id)
            name = ""
            last_active = membership.created_at
            if user_row is not None:
                name = user_row.name
                last_active = user_row.last_active
            if not name:
                local_part = email.split("@", 1)[0].replace(".", " ").strip()
                name = " ".join(piece.capitalize() for piece in local_part.split()) or email
            users[membership.id] = UserAccount(
                id=(user_row.id if user_row is not None else membership.id),
                name=name,
                email=email,
                role=self._display_role(membership.role),
                lastActive=last_active,
                authProvider="oidc",
                orgId=membership.org_id,
                orgType=(org.org_type if org is not None else None),
            )

        for row in rows:
            email = (row.email or "").strip().lower()
            if any(existing.email == email for existing in users.values()):
                continue
            users[row.id] = UserAccount(
                id=row.id,
                name=row.name,
                email=row.email,
                role=self._display_role(row.role),
                lastActive=row.last_active,
                authProvider="local",
                orgId=None,
                orgType=None,
            )
        return users

    def get_instances(
        self,
        search: str | None,
        health: str | None,
        sync_status: str | None,
        channel: str | None,
        region: str | None,
        page: int,
        page_size: int,
        principal: AccessPrincipal | None = None,
    ) -> tuple[list[InstanceSummary], int]:
        with self.db.session() as session:
            rows = session.scalars(select(CPInstance)).all()
            metrics_refreshed = False
            if self.control_action_mode == "tenant_api":
                for row in rows:
                    metrics_refreshed = (
                        self._refresh_instance_metrics_from_tenant_api(session, row)
                        or metrics_refreshed
                    )
            if metrics_refreshed:
                session.commit()
            db_status_by_instance = {
                row.instance_id: row.status
                for row in session.scalars(select(CPInstanceDatabase)).all()
            }
            items = [
                self._instance_summary(row, database_status=db_status_by_instance.get(row.id))
                for row in rows
                if self._can_access_instance(
                    session, principal=principal, row=row, capability="view_instance"
                )
            ]

        if search:
            q = search.lower()
            items = [
                i
                for i in items
                if q in i.customer.lower()
                or q in i.slug.lower()
                or q in i.id.lower()
                or q in i.region.lower()
            ]
        if health:
            items = [i for i in items if i.health == health]
        if sync_status:
            normalized_sync_status = _normalize_sync_status(sync_status)
            items = [i for i in items if i.syncStatus == normalized_sync_status]
        if channel:
            items = [i for i in items if i.channel == channel]
        if region:
            items = [i for i in items if i.region == region]
        return _paginate(items, page, page_size)

    def get_instance(
        self, instance_id: str, principal: AccessPrincipal | None = None
    ) -> InstanceDetail:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                row = session.scalars(select(CPInstance).order_by(CPInstance.id.asc())).first()
                if row is None:
                    raise LookupError("no instances available")
            if not self._can_access_instance(
                session, principal=principal, row=row, capability="view_instance"
            ):
                raise PermissionError("instance access denied")
            if self.control_action_mode == "tenant_api":
                if self._refresh_instance_metrics_from_tenant_api(session, row, force=True):
                    session.commit()
            db_row = session.get(CPInstanceDatabase, row.id)
            return self._instance_detail(
                row,
                database_status=(db_row.status if db_row is not None else None),
            )

    def authorize_instance_capability(
        self, instance_id: str, capability: str, principal: AccessPrincipal | None
    ) -> bool:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                return False
            return self._can_access_instance(
                session, principal=principal, row=row, capability=capability
            )

    def authorize_provision(self, principal: AccessPrincipal | None) -> bool:
        if principal is None:
            return True
        if principal.role == "provider_superadmin":
            return True
        if principal.org_type == "partner":
            with self.db.session() as session:
                entitlement = session.get(CPEntitlement, principal.org_id)
                return bool(entitlement and entitlement.allow_instance_provisioning)
        return False

    def org_entitlements(self, org_id: str) -> dict[str, object]:
        with self.db.session() as session:
            row = session.get(CPEntitlement, org_id)
            if row is None:
                raise LookupError("entitlements not found")
            return {
                "orgId": row.org_id,
                "maxInstances": row.max_instances,
                "maxManagedCustomers": row.max_managed_customers,
                "allowInstanceProvisioning": row.allow_instance_provisioning,
                "allowComplianceReporting": row.allow_compliance_reporting,
                "allowSharedInstanceMode": row.allow_shared_instance_mode,
                "allowAdvancedSupportControls": row.allow_advanced_support_controls,
                "updatedAt": row.updated_at,
            }

    def update_org_entitlements(
        self,
        *,
        org_id: str,
        max_instances: int | None = None,
        max_managed_customers: int | None = None,
        allow_instance_provisioning: bool | None = None,
        allow_compliance_reporting: bool | None = None,
        allow_shared_instance_mode: bool | None = None,
        allow_advanced_support_controls: bool | None = None,
    ) -> dict[str, object]:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPEntitlement, org_id)
                if row is None:
                    raise LookupError("entitlements not found")
                if max_instances is not None:
                    row.max_instances = max(0, int(max_instances))
                if max_managed_customers is not None:
                    row.max_managed_customers = max(0, int(max_managed_customers))
                if allow_instance_provisioning is not None:
                    row.allow_instance_provisioning = bool(allow_instance_provisioning)
                if allow_compliance_reporting is not None:
                    row.allow_compliance_reporting = bool(allow_compliance_reporting)
                if allow_shared_instance_mode is not None:
                    row.allow_shared_instance_mode = bool(allow_shared_instance_mode)
                if allow_advanced_support_controls is not None:
                    row.allow_advanced_support_controls = bool(allow_advanced_support_controls)
                row.updated_at = _now()
            return self.org_entitlements(org_id)

    def create_support_grant(
        self,
        *,
        instance_id: str,
        requested_by: str,
        capabilities: list[str],
        starts_at: str,
        expires_at: str,
        reason: str | None = None,
        ticket_ref: str | None = None,
    ) -> dict[str, object]:
        now = _now()
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPInstance, instance_id)
                if row is None:
                    raise LookupError("instance not found")
                access = session.get(CPInstanceAccess, instance_id)
                if access is None:
                    raise LookupError("instance access mapping not found")
                grant = CPSupportGrant(
                    id=f"gr-{uuid4().hex[:10]}",
                    customer_org_id=access.owner_customer_org_id,
                    instance_id=instance_id,
                    status="pending",
                    requested_by=requested_by,
                    approved_by=None,
                    capabilities_json=[
                        str(item).strip() for item in capabilities if str(item).strip()
                    ],
                    reason=(reason or "").strip() or None,
                    ticket_ref=(ticket_ref or "").strip() or None,
                    starts_at=starts_at,
                    expires_at=expires_at,
                    created_at=now,
                    updated_at=now,
                )
                session.add(grant)
                return self._support_grant_payload(grant)

    def approve_support_grant(self, *, grant_id: str, approved_by: str) -> dict[str, object]:
        with self.lock:
            with self.db.session() as session:
                grant = session.get(CPSupportGrant, grant_id)
                if grant is None:
                    raise LookupError("support grant not found")
                grant.status = "approved"
                grant.approved_by = approved_by
                grant.updated_at = _now()
                return self._support_grant_payload(grant)

    def revoke_support_grant(self, *, grant_id: str, approved_by: str) -> dict[str, object]:
        with self.lock:
            with self.db.session() as session:
                grant = session.get(CPSupportGrant, grant_id)
                if grant is None:
                    raise LookupError("support grant not found")
                grant.status = "revoked"
                grant.approved_by = approved_by
                grant.updated_at = _now()
                return self._support_grant_payload(grant)

    def list_support_grants(
        self,
        *,
        instance_id: str | None = None,
        status: str | None = None,
        principal: AccessPrincipal | None = None,
    ) -> list[dict[str, object]]:
        with self.db.session() as session:
            stmt = select(CPSupportGrant).order_by(CPSupportGrant.created_at.desc())
            if instance_id:
                stmt = stmt.where(CPSupportGrant.instance_id == instance_id)
            if status:
                stmt = stmt.where(CPSupportGrant.status == status)
            rows = session.scalars(stmt).all()
            filtered: list[CPSupportGrant] = []
            for row in rows:
                if principal is None:
                    filtered.append(row)
                    continue
                if principal.org_type == "provider":
                    filtered.append(row)
                    continue
                if principal.org_type == "customer":
                    if row.customer_org_id == principal.org_id:
                        filtered.append(row)
                    continue
                if principal.org_type == "partner":
                    access = session.get(CPInstanceAccess, row.instance_id)
                    if access and access.managed_by_partner_org_id == principal.org_id:
                        filtered.append(row)
                    continue
            return [self._support_grant_payload(row) for row in filtered]

    def get_support_grant(self, grant_id: str) -> dict[str, object]:
        with self.db.session() as session:
            row = session.get(CPSupportGrant, grant_id)
            if row is None:
                raise LookupError("support grant not found")
            return self._support_grant_payload(row)

    @staticmethod
    def _support_grant_payload(row: CPSupportGrant) -> dict[str, object]:
        return {
            "id": row.id,
            "customerOrgId": row.customer_org_id,
            "instanceId": row.instance_id,
            "status": row.status,
            "requestedBy": row.requested_by,
            "approvedBy": row.approved_by,
            "capabilities": list(row.capabilities_json or []),
            "reason": row.reason,
            "ticketRef": row.ticket_ref,
            "startsAt": row.starts_at,
            "expiresAt": row.expires_at,
            "createdAt": row.created_at,
            "updatedAt": row.updated_at,
        }

    def _apply_sync_request(
        self,
        session,
        row: CPInstance,
        reason: str,
        force: bool,
        actor: str = "operator@local",
        scope: str = "instance",
        idempotency_key: str | None = None,
    ) -> None:
        applied_revision: str | None = None
        if force:
            applied_revision = self._latest_published_revision_for_channel(session, row.channel)

        warning_errors: list[str] = []
        action_errors: list[str] = []
        if force and self.control_action_mode == "tenant_api":
            try:
                tenant_revision = self._sync_instance_via_tenant_api(row)
                if tenant_revision:
                    applied_revision = tenant_revision
            except RuntimeError as exc:
                warning_errors.append(f"feed sync failed: {exc}")

        if force:
            try:
                self._refresh_instance_images(session, row)
            except RuntimeError as exc:
                action_errors.append(f"image rollout failed: {exc}")

        warning_error = "; ".join(warning_errors) if warning_errors else None
        action_error = "; ".join(action_errors) if action_errors else None
        sync_note = "; ".join([*warning_errors, *action_errors]) or None

        row.sync_status = "failed" if action_error else ("pending" if not force else "synced")
        if force and applied_revision and not action_error:
            row.last_revision = applied_revision
        row.last_heartbeat = _now()
        feed_status = dict(row.feed_status_json)
        feed_status["lastCheckedAt"] = _now()
        if force and applied_revision and not action_error:
            feed_status["lastAppliedRevision"] = applied_revision
        if sync_note:
            feed_status["lastError"] = sync_note
        else:
            feed_status["lastError"] = None
        row.feed_status_json = feed_status

        events = list(row.recent_events_json)
        sync_message = f"Manual sync requested ({reason})"
        if action_error:
            sync_message = f"Sync failed ({reason}): {sync_note}"
        elif warning_error:
            sync_message = f"Sync completed with warnings ({reason}): {warning_error}"
        events.insert(
            0,
            {
                "id": str(uuid4()),
                "message": sync_message,
                "timestamp": _now(),
                "type": "sync",
            },
        )
        row.recent_events_json = events[:20]

        session.add(
            CPAuditEvent(
                id=str(uuid4()),
                actor=actor,
                action="instance.sync",
                instance_id=row.id,
                instance_name=row.customer,
                timestamp=_now(),
                metadata_json={
                    "reason": reason,
                    "force": str(force).lower(),
                    "scope": scope,
                    "applied_revision": applied_revision or "",
                    "mode": self.control_action_mode,
                    "error": sync_note or "",
                    "warning": warning_error or "",
                    "idempotency_key": (idempotency_key or "").strip(),
                },
            )
        )
        session.add(
            CPActivity(
                id=str(uuid4()),
                type="instance_sync",
                message=f"{row.customer} sync triggered",
                timestamp=_now(),
                instance_id=row.id,
                revision=None,
                channel=None,
            )
        )
        if action_error:
            raise RuntimeError(sync_note or action_error)

    def _refresh_instance_images(self, session, row: CPInstance) -> None:
        api_image_override, ui_image_override = self._effective_images_for_channel(
            session=session,
            channel=row.channel,
        )
        result = self.provisioning.refresh_instance_release(
            slug=row.slug,
            channel=row.channel,
            environment=row.environment,
            api_image_override=api_image_override,
            ui_image_override=ui_image_override,
            verify_rollout=False,
        )
        if not result.ok:
            raise RuntimeError(result.error or "image refresh failed")

    @staticmethod
    def _latest_published_revision_for_channel(session, channel: str) -> str | None:
        row = session.scalars(
            select(CPFeedRevision)
            .where((CPFeedRevision.channel == channel) & (CPFeedRevision.status == "published"))
            .order_by(CPFeedRevision.published_at.desc())
        ).first()
        if row is None:
            return None
        return row.revision

    def trigger_sync(
        self,
        instance_id: str,
        reason: str,
        force: bool,
        actor: str = "operator@local",
        idempotency_key: str | None = None,
    ) -> None:
        with self.lock:
            with self.db.session() as session:
                if self._is_duplicate_action(
                    session=session,
                    action="instance.sync",
                    idempotency_key=idempotency_key,
                ):
                    return
                row = session.get(CPInstance, instance_id)
                if row is None:
                    return
                self._apply_sync_request(
                    session=session,
                    row=row,
                    reason=reason,
                    force=force,
                    actor=actor,
                    scope="instance",
                    idempotency_key=idempotency_key,
                )

    def trigger_environment_sync(
        self,
        environment: Literal["dev", "prod"],
        reason: str,
        force: bool,
        actor: str = "operator@local",
        include_frozen: bool = False,
        include_instance_ids: list[str] | None = None,
        exclude_instance_ids: list[str] | None = None,
        idempotency_key: str | None = None,
    ) -> EnvironmentSyncResult:
        include_set = {item.strip() for item in include_instance_ids or [] if item.strip()}
        exclude_set = {item.strip() for item in exclude_instance_ids or [] if item.strip()}
        environment_values = (
            {"prod", "production", "live"}
            if environment == "prod"
            else {"dev", "development", "staging", "stage", "test"}
        )

        with self.lock:
            with self.db.session() as session:
                if self._is_duplicate_action(
                    session=session,
                    action="instance.sync",
                    idempotency_key=idempotency_key,
                ):
                    return EnvironmentSyncResult(
                        environment=environment,
                        targeted=0,
                        updated=0,
                        skippedFrozen=0,
                        skippedExcluded=0,
                        failed=0,
                        deduplicated=True,
                        updatedInstanceIds=[],
                        targetedInstanceIds=[],
                        skippedFrozenInstanceIds=[],
                        skippedExcludedInstanceIds=[],
                        failedInstanceIds=[],
                        failureReasons={},
                    )
                query = select(CPInstance).where(
                    func.lower(func.trim(CPInstance.environment)).in_(environment_values)
                )
                if include_set:
                    query = query.where(CPInstance.id.in_(include_set))
                rows = session.scalars(query).all()

                updated_instance_ids: list[str] = []
                targeted_instance_ids = [row.id for row in rows]
                skipped_frozen_instance_ids: list[str] = []
                skipped_excluded_instance_ids: list[str] = []
                failed_instance_ids: list[str] = []
                failure_reasons: dict[str, str] = {}
                skipped_frozen = 0
                skipped_excluded = 0
                failed = 0
                targeted = len(rows)

                for row in rows:
                    if row.id in exclude_set:
                        skipped_excluded += 1
                        skipped_excluded_instance_ids.append(row.id)
                        continue
                    if row.frozen and not include_frozen:
                        skipped_frozen += 1
                        skipped_frozen_instance_ids.append(row.id)
                        continue
                    try:
                        self._apply_sync_request(
                            session=session,
                            row=row,
                            reason=reason,
                            force=force,
                            actor=actor,
                            scope=f"environment:{environment}",
                            idempotency_key=idempotency_key,
                        )
                        updated_instance_ids.append(row.id)
                    except RuntimeError as exc:
                        failed += 1
                        failed_instance_ids.append(row.id)
                        failure_reasons[row.id] = str(exc)

                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="instance.sync.environment",
                        instance_id=None,
                        instance_name=None,
                        timestamp=_now(),
                        metadata_json={
                            "environment": environment,
                            "reason": reason,
                            "force": str(force).lower(),
                            "include_frozen": str(include_frozen).lower(),
                            "targeted": str(targeted),
                            "updated": str(len(updated_instance_ids)),
                            "skipped_frozen": str(skipped_frozen),
                            "skipped_excluded": str(skipped_excluded),
                            "failed": str(failed),
                            "failed_instance_ids": ",".join(failed_instance_ids),
                            "idempotency_key": (idempotency_key or "").strip(),
                        },
                    )
                )
                session.add(
                    CPActivity(
                        id=str(uuid4()),
                        type="environment_sync",
                        message=(
                            f"{environment.upper()} sync queued: updated={len(updated_instance_ids)} "
                            f"targeted={targeted} failed={failed} "
                            f"skipped_frozen={skipped_frozen} skipped_excluded={skipped_excluded}"
                        ),
                        timestamp=_now(),
                        instance_id=None,
                        revision=None,
                        channel=None,
                    )
                )

        return EnvironmentSyncResult(
            environment=environment,
            targeted=targeted,
            updated=len(updated_instance_ids),
            skippedFrozen=skipped_frozen,
            skippedExcluded=skipped_excluded,
            failed=failed,
            deduplicated=False,
            updatedInstanceIds=updated_instance_ids,
            targetedInstanceIds=targeted_instance_ids,
            skippedFrozenInstanceIds=skipped_frozen_instance_ids,
            skippedExcludedInstanceIds=skipped_excluded_instance_ids,
            failedInstanceIds=failed_instance_ids,
            failureReasons=failure_reasons,
        )

    def set_freeze(
        self,
        instance_id: str,
        frozen: bool,
        reason: str,
        actor: str = "operator@local",
        idempotency_key: str | None = None,
    ) -> None:
        with self.lock:
            with self.db.session() as session:
                action = "instance.freeze" if frozen else "instance.unfreeze"
                if self._is_duplicate_action(
                    session=session,
                    action=action,
                    idempotency_key=idempotency_key,
                ):
                    return
                row = session.get(CPInstance, instance_id)
                if row is None:
                    return
                if self.control_action_mode == "tenant_api":
                    self._set_instance_freeze_via_tenant_api(row, frozen=frozen)
                row.frozen = frozen
                row.sync_status = "frozen" if frozen else "pending"

                events = list(row.recent_events_json)
                events.insert(
                    0,
                    {
                        "id": str(uuid4()),
                        "message": f"{'Frozen' if frozen else 'Unfrozen'} ({reason})",
                        "timestamp": _now(),
                        "type": "freeze",
                    },
                )
                row.recent_events_json = events[:20]

                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action=action,
                        instance_id=instance_id,
                        instance_name=row.customer,
                        timestamp=_now(),
                        metadata_json={
                            "reason": reason,
                            "idempotency_key": (idempotency_key or "").strip(),
                        },
                    )
                )
                session.add(
                    CPActivity(
                        id=str(uuid4()),
                        type="instance_freeze" if frozen else "instance_unfreeze",
                        message=f"{row.customer} {'frozen' if frozen else 'unfrozen'}",
                        timestamp=_now(),
                        instance_id=instance_id,
                        revision=None,
                        channel=None,
                    )
                )

    def update_instance_metadata(
        self,
        instance_id: str,
        reason: str,
        actor: str = "operator@local",
        environment: str | None = None,
        labels: dict[str, str] | None = None,
    ) -> InstanceDetail:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPInstance, instance_id)
                if row is None:
                    raise LookupError("instance not found")

                before_environment = row.environment
                before_labels = dict(row.labels_json or {})
                changed = False

                if environment is not None:
                    normalized = self._normalize_environment(environment)
                    if normalized != row.environment:
                        row.environment = normalized
                        changed = True

                if labels is not None:
                    normalized_labels = {
                        str(key).strip(): str(value).strip()
                        for key, value in labels.items()
                        if str(key).strip()
                    }
                    if normalized_labels != before_labels:
                        row.labels_json = normalized_labels
                        changed = True

                if changed:
                    session.add(
                        CPAuditEvent(
                            id=str(uuid4()),
                            actor=actor,
                            action="instance.metadata.update",
                            instance_id=row.id,
                            instance_name=row.customer,
                            timestamp=_now(),
                            metadata_json={
                                "reason": reason,
                                "environment_before": before_environment,
                                "environment_after": row.environment,
                                "labels_before": ",".join(sorted(before_labels.keys())),
                                "labels_after": ",".join(sorted((row.labels_json or {}).keys())),
                            },
                        )
                    )
                    session.add(
                        CPActivity(
                            id=str(uuid4()),
                            type="instance_sync",
                            message=f"{row.customer} metadata updated",
                            timestamp=_now(),
                            instance_id=row.id,
                            revision=None,
                            channel=None,
                        )
                    )

                return self._instance_detail(row)

    @staticmethod
    def _tenant_api_host_for_instance(slug: str, tenant_url: str, api_host_prefix: str) -> str:
        tenant_host = tenant_url.replace("https://", "").replace("http://", "").split("/", 1)[0]
        if tenant_host.startswith(f"{slug}."):
            base_domain = tenant_host[len(slug) + 1 :]
        else:
            base_domain = tenant_host.split(".", 1)[1] if "." in tenant_host else tenant_host
        return f"{api_host_prefix}-{slug}.{base_domain}"

    @staticmethod
    def _normalize_string_list(values: list[str] | None) -> list[str]:
        if not values:
            return []
        return [item.strip() for item in values if item and item.strip()]

    @staticmethod
    def _is_duplicate_action(session, *, action: str, idempotency_key: str | None) -> bool:
        key = (idempotency_key or "").strip()
        if not key:
            return False
        events = session.scalars(
            select(CPAuditEvent)
            .where(CPAuditEvent.action == action)
            .order_by(CPAuditEvent.timestamp.desc())
            .limit(500)
        ).all()
        for event in events:
            metadata = event.metadata_json or {}
            if metadata.get("idempotency_key") == key:
                return True
        return False

    def _tenant_admin_request(
        self,
        *,
        base_url: str,
        path: str,
        method: str,
        admin_key: str,
        tenant_id: str | None = None,
        host_header: str | None = None,
        body: dict[str, object] | None = None,
    ) -> dict[str, object]:
        payload_bytes: bytes | None = None
        if body is not None:
            payload_bytes = json.dumps(body).encode("utf-8")
        headers = {
            "X-Admin-Key": admin_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if tenant_id:
            headers["X-Tenant-ID"] = tenant_id
        if host_header:
            headers["Host"] = host_header
        request = Request(
            url=f"{base_url}{path}",
            method=method,
            data=payload_bytes,
            headers=headers,
        )
        try:
            context = None
            if not self.control_tenant_api_verify_tls:
                context = ssl._create_unverified_context()
            with urlopen(
                request,
                timeout=self.control_tenant_api_timeout_seconds,
                context=context,
            ) as response:
                raw = response.read().decode("utf-8")
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RuntimeError(
                f"tenant admin request failed ({method} {path}, http {exc.code}): {detail or exc.reason}"
            ) from exc
        except URLError as exc:
            raise RuntimeError(
                f"tenant admin request failed ({method} {path}): {exc.reason}"
            ) from exc
        try:
            parsed = json.loads(raw or "{}")
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"tenant admin request returned invalid JSON for {path}") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError(f"tenant admin request returned unexpected payload for {path}")
        return parsed

    def _tenant_api_base_url_for_instance(self, instance: CPInstance) -> str:
        if self.control_tenant_api_origin:
            return self.control_tenant_api_origin
        api_host_prefix = (self.provisioning.api_host_prefix or "api").strip() or "api"
        tenant_api_host = self._tenant_api_host_for_instance(
            slug=instance.slug,
            tenant_url=instance.tenant_url,
            api_host_prefix=api_host_prefix,
        )
        return f"https://{tenant_api_host}"

    def _tenant_instance_admin_request(
        self,
        *,
        row: CPInstance,
        path: str,
        method: str = "GET",
        body: dict[str, object] | None = None,
    ) -> dict[str, object]:
        admin_key = (self.control_tenant_admin_key or "").strip()
        if not admin_key:
            raise RuntimeError("missing CONTROL_TENANT_ADMIN_KEY")
        tenant_api_base_url = self._tenant_api_base_url_for_instance(row)
        target_host = self._tenant_api_host_for_instance(
            slug=row.slug,
            tenant_url=row.tenant_url,
            api_host_prefix=(self.provisioning.api_host_prefix or "api").strip() or "api",
        )
        tenant_id = (row.labels_json or {}).get("tenant.id")
        last_error: RuntimeError | None = None
        for prefix in ("/v1", "/api/v1"):
            try:
                return self._tenant_admin_request(
                    base_url=tenant_api_base_url,
                    path=f"{prefix}{path}",
                    method=method,
                    body=body,
                    admin_key=admin_key,
                    tenant_id=tenant_id,
                    host_header=target_host if self.control_tenant_api_origin else None,
                )
            except RuntimeError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        raise RuntimeError("tenant admin request failed")

    def _instance_tenant_id(self, row: CPInstance) -> str:
        tenant_id = str((row.labels_json or {}).get("tenant.id") or "").strip()
        if tenant_id:
            return tenant_id
        resolved = self._resolve_instance_tenant_id(row)
        if not resolved:
            raise RuntimeError("instance tenant id unresolved")
        return resolved

    def instance_report_scorecard(
        self,
        *,
        instance_id: str,
        baseline_pack_id: str,
        framework: str | None,
        severity: str | None,
        include_exceptions: bool,
        principal: AccessPrincipal | None = None,
    ) -> dict[str, object]:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                raise LookupError("instance not found")
            if not self._can_access_instance(
                session, principal=principal, row=row, capability="view_reporting"
            ):
                raise PermissionError("reporting access denied")
        tenant_id = self._instance_tenant_id(row)
        query_params: dict[str, str] = {
            "baseline_pack_id": baseline_pack_id,
            "include_exceptions": str(bool(include_exceptions)).lower(),
        }
        if framework:
            query_params["framework"] = framework
        if severity:
            query_params["severity"] = severity
        query = urlencode(query_params)
        return self._tenant_instance_admin_request(
            row=row,
            path=f"/tenants/{tenant_id}/reports/compliance/scorecard?{query}",
            method="GET",
        )

    def instance_report_baseline_packs(
        self, *, instance_id: str, principal: AccessPrincipal | None = None
    ) -> dict[str, object]:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                raise LookupError("instance not found")
            if not self._can_access_instance(
                session, principal=principal, row=row, capability="view_reporting"
            ):
                raise PermissionError("reporting access denied")
        query = urlencode(
            {"include_inactive": "false", "baseline_pack_only": "true", "limit": 500, "offset": 0}
        )
        return self._tenant_instance_admin_request(
            row=row,
            path=f"/admin/policies?{query}",
            method="GET",
        )

    def instance_report_device_posture_trend(
        self,
        *,
        instance_id: str,
        baseline_pack_id: str,
        window_days: int,
        framework: str | None,
        severity: str | None,
        include_exceptions: bool,
        principal: AccessPrincipal | None = None,
    ) -> dict[str, object]:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                raise LookupError("instance not found")
            if not self._can_access_instance(
                session, principal=principal, row=row, capability="view_reporting"
            ):
                raise PermissionError("reporting access denied")
        tenant_id = self._instance_tenant_id(row)
        query_params: dict[str, str] = {
            "baseline_pack_id": baseline_pack_id,
            "window_days": str(max(1, min(365, int(window_days)))),
            "include_exceptions": str(bool(include_exceptions)).lower(),
        }
        if framework:
            query_params["framework"] = framework
        if severity:
            query_params["severity"] = severity
        query = urlencode(query_params)
        return self._tenant_instance_admin_request(
            row=row,
            path=f"/tenants/{tenant_id}/reports/compliance/device-posture-trend?{query}",
            method="GET",
        )

    def instance_report_waiver_aging(
        self,
        *,
        instance_id: str,
        baseline_pack_id: str,
        principal: AccessPrincipal | None = None,
    ) -> dict[str, object]:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                raise LookupError("instance not found")
            if not self._can_access_instance(
                session, principal=principal, row=row, capability="view_reporting"
            ):
                raise PermissionError("reporting access denied")
        tenant_id = self._instance_tenant_id(row)
        query = urlencode({"baseline_pack_id": baseline_pack_id})
        return self._tenant_instance_admin_request(
            row=row,
            path=f"/tenants/{tenant_id}/reports/compliance/waiver-aging?{query}",
            method="GET",
        )

    def instance_report_export_create(
        self,
        *,
        instance_id: str,
        baseline_pack_id: str,
        window_days: int,
        framework: str | None,
        severity: str | None,
        include_exceptions: bool,
        principal: AccessPrincipal | None = None,
    ) -> dict[str, object]:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                raise LookupError("instance not found")
            if not self._can_access_instance(
                session, principal=principal, row=row, capability="view_reporting"
            ):
                raise PermissionError("reporting access denied")
        tenant_id = self._instance_tenant_id(row)
        return self._tenant_instance_admin_request(
            row=row,
            path=f"/tenants/{tenant_id}/reports/compliance/exports",
            method="POST",
            body={
                "baseline_pack_id": baseline_pack_id,
                "window_days": max(1, min(365, int(window_days))),
                "framework": framework,
                "severity": severity,
                "include_exceptions": include_exceptions,
            },
        )

    def instance_report_export_list(
        self,
        *,
        instance_id: str,
        baseline_pack_id: str | None,
        limit: int,
        offset: int,
        principal: AccessPrincipal | None = None,
    ) -> dict[str, object]:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                raise LookupError("instance not found")
            if not self._can_access_instance(
                session, principal=principal, row=row, capability="view_reporting"
            ):
                raise PermissionError("reporting access denied")
        tenant_id = self._instance_tenant_id(row)
        query_params: dict[str, str] = {
            "limit": str(max(1, min(200, int(limit)))),
            "offset": str(max(0, int(offset))),
        }
        if baseline_pack_id:
            query_params["baseline_pack_id"] = baseline_pack_id
        query = urlencode(query_params)
        return self._tenant_instance_admin_request(
            row=row,
            path=f"/tenants/{tenant_id}/reports/compliance/exports?{query}",
            method="GET",
        )

    def instance_report_export_status(
        self,
        *,
        instance_id: str,
        export_id: str,
        principal: AccessPrincipal | None = None,
    ) -> dict[str, object]:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                raise LookupError("instance not found")
            if not self._can_access_instance(
                session, principal=principal, row=row, capability="view_reporting"
            ):
                raise PermissionError("reporting access denied")
        tenant_id = self._instance_tenant_id(row)
        return self._tenant_instance_admin_request(
            row=row,
            path=f"/tenants/{tenant_id}/reports/compliance/exports/{export_id}",
            method="GET",
        )

    def instance_report_export_download_bytes(
        self,
        *,
        instance_id: str,
        export_id: str,
        principal: AccessPrincipal | None = None,
    ) -> bytes:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                raise LookupError("instance not found")
            if not self._can_access_instance(
                session, principal=principal, row=row, capability="view_reporting"
            ):
                raise PermissionError("reporting access denied")
        tenant_id = self._instance_tenant_id(row)
        admin_key = (self.control_tenant_admin_key or "").strip()
        if not admin_key:
            raise RuntimeError("missing CONTROL_TENANT_ADMIN_KEY")
        tenant_api_base_url = self._tenant_api_base_url_for_instance(row)
        target_host = self._tenant_api_host_for_instance(
            slug=row.slug,
            tenant_url=row.tenant_url,
            api_host_prefix=(self.provisioning.api_host_prefix or "api").strip() or "api",
        )
        headers = {"X-Admin-Key": admin_key, "Accept": "application/zip"}
        headers["X-Tenant-ID"] = tenant_id
        if self.control_tenant_api_origin:
            headers["Host"] = target_host

        last_error: RuntimeError | None = None
        for prefix in ("/v1", "/api/v1"):
            req = Request(
                url=(
                    f"{tenant_api_base_url}{prefix}/tenants/{tenant_id}"
                    f"/reports/compliance/exports/{export_id}/download"
                ),
                method="GET",
                headers=headers,
            )
            try:
                context = (
                    None if self.control_tenant_api_verify_tls else ssl._create_unverified_context()
                )
                with urlopen(
                    req,
                    timeout=self.control_tenant_api_timeout_seconds,
                    context=context,
                ) as response:
                    return response.read()
            except HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="ignore")
                last_error = RuntimeError(
                    f"tenant export download failed (http {exc.code}): {detail or exc.reason}"
                )
            except URLError as exc:
                last_error = RuntimeError(f"tenant export download failed: {exc.reason}")
        if last_error is not None:
            raise last_error
        raise RuntimeError("tenant export download failed")

    @staticmethod
    def _extract_tenant_items(payload: dict[str, object]) -> list[dict[str, object]]:
        raw_items = payload.get("items")
        if not isinstance(raw_items, list):
            return []
        return [item for item in raw_items if isinstance(item, dict)]

    def _resolve_instance_tenant_id(self, row: CPInstance) -> str | None:
        labels = dict(row.labels_json or {})
        existing = str(labels.get("tenant.id") or "").strip()
        if existing:
            return existing

        admin_key = (self.control_tenant_admin_key or "").strip()
        if not admin_key:
            return None
        tenant_api_base_url = self._tenant_api_base_url_for_instance(row)
        target_host = self._tenant_api_host_for_instance(
            slug=row.slug,
            tenant_url=row.tenant_url,
            api_host_prefix=(self.provisioning.api_host_prefix or "api").strip() or "api",
        )

        tenants_payload: dict[str, object] | None = None
        for prefix in ("/v1", "/api/v1"):
            try:
                tenants_payload = self._tenant_admin_request(
                    base_url=tenant_api_base_url,
                    path=f"{prefix}/admin/tenants?limit=100&offset=0",
                    method="GET",
                    admin_key=admin_key,
                    host_header=target_host if self.control_tenant_api_origin else None,
                )
                break
            except RuntimeError:
                continue

        if tenants_payload is None:
            return None

        items = self._extract_tenant_items(tenants_payload)
        if len(items) == 1:
            single = str(items[0].get("id") or "").strip()
            return single or None

        non_default_ids = [
            str(item.get("id") or "").strip()
            for item in items
            if str(item.get("id") or "").strip()
            and str(item.get("id") or "").strip() != "00000000-0000-0000-0000-000000000001"
        ]
        if len(non_default_ids) == 1:
            return non_default_ids[0]
        return None

    def _collect_instance_metrics_via_tenant_api(
        self, row: CPInstance
    ) -> tuple[dict[str, int], str | None]:
        admin_key = (self.control_tenant_admin_key or "").strip()
        if not admin_key:
            raise RuntimeError("missing CONTROL_TENANT_ADMIN_KEY")

        tenant_api_base_url = self._tenant_api_base_url_for_instance(row)
        target_host = self._tenant_api_host_for_instance(
            slug=row.slug,
            tenant_url=row.tenant_url,
            api_host_prefix=(self.provisioning.api_host_prefix or "api").strip() or "api",
        )
        tenant_id = self._resolve_instance_tenant_id(row)

        devices_count = 0
        policies_count = 0
        runs_24h = 0
        failures_24h = 0
        cutoff = datetime.now(tz=UTC) - timedelta(hours=24)
        limit = 500

        last_error: RuntimeError | None = None
        for prefix in ("/v1", "/api/v1"):
            try:
                # Devices list currently does not expose total count; page through.
                offset = 0
                while True:
                    devices_payload = self._tenant_admin_request(
                        base_url=tenant_api_base_url,
                        path=f"{prefix}/admin/devices?limit={limit}&offset={offset}",
                        method="GET",
                        admin_key=admin_key,
                        tenant_id=tenant_id,
                        host_header=target_host if self.control_tenant_api_origin else None,
                    )
                    batch = self._extract_tenant_items(devices_payload)
                    devices_count += len(batch)
                    if len(batch) < limit:
                        break
                    offset += limit

                policies_payload = self._tenant_admin_request(
                    base_url=tenant_api_base_url,
                    path=f"{prefix}/admin/policies?limit=1&offset=0",
                    method="GET",
                    admin_key=admin_key,
                    tenant_id=tenant_id,
                    host_header=target_host if self.control_tenant_api_origin else None,
                )
                policies_total_raw = policies_payload.get("total")
                if isinstance(policies_total_raw, int):
                    policies_count = max(0, policies_total_raw)
                else:
                    policies_count = len(self._extract_tenant_items(policies_payload))

                # Count runs in the last 24h with pagination in descending started_at order.
                offset = 0
                while True:
                    runs_payload = self._tenant_admin_request(
                        base_url=tenant_api_base_url,
                        path=f"{prefix}/admin/runs?limit={limit}&offset={offset}",
                        method="GET",
                        admin_key=admin_key,
                        tenant_id=tenant_id,
                        host_header=target_host if self.control_tenant_api_origin else None,
                    )
                    runs = self._extract_tenant_items(runs_payload)
                    if not runs:
                        break

                    stop_paging = False
                    for run in runs:
                        started_at_raw = run.get("started_at")
                        if not isinstance(started_at_raw, str) or not started_at_raw.strip():
                            continue
                        try:
                            started_at = _parse_timestamp(started_at_raw.strip())
                        except ValueError:
                            continue
                        if started_at < cutoff:
                            stop_paging = True
                            continue
                        runs_24h += 1
                        status_value = str(run.get("status") or "").strip().lower()
                        if status_value in {"failed", "error"}:
                            failures_24h += 1
                    if stop_paging or len(runs) < limit:
                        break
                    offset += limit

                last_error = None
                break
            except RuntimeError as exc:
                last_error = exc

        if last_error is not None:
            raise last_error

        metrics = {
            "devices": devices_count,
            "policies": policies_count,
            "runs24h": runs_24h,
            "failures24h": failures_24h,
        }
        return metrics, tenant_id

    def _refresh_instance_metrics_from_tenant_api(
        self, session, row: CPInstance, *, force: bool = False
    ) -> bool:
        feed_status = dict(row.feed_status_json or {})
        if not force:
            last_refresh = str(feed_status.get("lastMetricsRefreshAt") or "").strip()
            if last_refresh:
                try:
                    if datetime.now(tz=UTC) - _parse_timestamp(last_refresh) < timedelta(
                        seconds=60
                    ):
                        return False
                except ValueError:
                    pass

        try:
            metrics, tenant_id = self._collect_instance_metrics_via_tenant_api(row)
        except RuntimeError:
            return False

        changed = False
        if dict(row.metrics_json or {}) != metrics:
            row.metrics_json = metrics
            changed = True

        labels = dict(row.labels_json or {})
        if tenant_id and labels.get("tenant.id") != tenant_id:
            labels["tenant.id"] = tenant_id
            row.labels_json = labels
            changed = True

        refreshed_at = _now()
        if feed_status.get("lastMetricsRefreshAt") != refreshed_at:
            feed_status["lastMetricsRefreshAt"] = refreshed_at
            row.feed_status_json = feed_status
            changed = True
        return changed

    def _sync_instance_via_tenant_api(self, row: CPInstance) -> str | None:
        admin_key = (self.control_tenant_admin_key or "").strip()
        if not admin_key:
            raise RuntimeError("missing CONTROL_TENANT_ADMIN_KEY")
        tenant_api_base_url = self._tenant_api_base_url_for_instance(row)
        target_host = self._tenant_api_host_for_instance(
            slug=row.slug,
            tenant_url=row.tenant_url,
            api_host_prefix=(self.provisioning.api_host_prefix or "api").strip() or "api",
        )
        tenant_id = (row.labels_json or {}).get("tenant.id")
        try_paths = ("/v1", "/api/v1")
        last_error: RuntimeError | None = None
        for prefix in try_paths:
            try:
                response = self._tenant_admin_request(
                    base_url=tenant_api_base_url,
                    path=f"{prefix}/admin/feed/sync-now",
                    method="POST",
                    admin_key=admin_key,
                    tenant_id=tenant_id,
                    host_header=target_host if self.control_tenant_api_origin else None,
                )
                revision = response.get("feed_revision")
                if isinstance(revision, str) and revision.strip():
                    return revision.strip()
                return None
            except RuntimeError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        return None

    def _set_instance_freeze_via_tenant_api(self, row: CPInstance, frozen: bool) -> None:
        admin_key = (self.control_tenant_admin_key or "").strip()
        if not admin_key:
            raise RuntimeError("missing CONTROL_TENANT_ADMIN_KEY")
        tenant_api_base_url = self._tenant_api_base_url_for_instance(row)
        target_host = self._tenant_api_host_for_instance(
            slug=row.slug,
            tenant_url=row.tenant_url,
            api_host_prefix=(self.provisioning.api_host_prefix or "api").strip() or "api",
        )
        tenant_id = (row.labels_json or {}).get("tenant.id")
        try_paths = ("/v1", "/api/v1")
        last_error: RuntimeError | None = None
        for prefix in try_paths:
            try:
                self._tenant_admin_request(
                    base_url=tenant_api_base_url,
                    path=f"{prefix}/admin/feed/freeze",
                    method="POST",
                    admin_key=admin_key,
                    tenant_id=tenant_id,
                    host_header=target_host if self.control_tenant_api_origin else None,
                    body={"frozen": frozen},
                )
                return
            except RuntimeError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error

    def enable_instance_keycloak(
        self,
        *,
        instance_id: str,
        reason: str,
        actor: str,
        force: bool,
        issuer_url: str | None,
        client_id: str | None,
        client_secret: str | None,
        scopes: str | None,
        email_claim: str | None,
        name_claim: str | None,
        groups_claim: str | None,
        allowed_domains: list[str] | None,
        required_groups: list[str] | None,
        role_mappings: dict[str, str] | None,
        export_admin_key: bool,
    ) -> EnableInstanceKeycloakResult:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPInstance, instance_id)
                if row is None:
                    raise LookupError("instance not found")
                environment = self._normalize_environment(row.environment)
                if environment != "dev" and not force:
                    raise ValueError(
                        "keycloak wiring is restricted to dev instances unless force=true"
                    )
                slug = row.slug
                tenant_url = row.tenant_url
                customer = row.customer
                label_tenant_id = str((row.labels_json or {}).get("tenant.id") or "").strip()

        admin_key = (os.getenv("CONTROL_K8S_BASELINER_ADMIN_KEY") or "").strip() or (
            os.getenv("CONTROL_ADMIN_KEY") or ""
        ).strip()
        if not admin_key:
            raise RuntimeError("missing CONTROL_K8S_BASELINER_ADMIN_KEY / CONTROL_ADMIN_KEY")

        tenant_api_host = self._tenant_api_host_for_instance(
            slug=slug,
            tenant_url=tenant_url,
            api_host_prefix=(self.provisioning.api_host_prefix or "api").strip() or "api",
        )
        tenant_api_base_url = (
            self.control_tenant_api_origin
            if self.control_tenant_api_origin
            else f"https://{tenant_api_host}"
        )

        tenant_id = label_tenant_id
        if not tenant_id:
            tenants: dict[str, object] | None = None
            last_tenant_err: RuntimeError | None = None
            for prefix in ("/v1", "/api/v1"):
                try:
                    tenants = self._tenant_admin_request(
                        base_url=tenant_api_base_url,
                        path=f"{prefix}/admin/tenants",
                        method="GET",
                        admin_key=admin_key,
                        host_header=tenant_api_host if self.control_tenant_api_origin else None,
                    )
                    last_tenant_err = None
                    break
                except RuntimeError as exc:
                    last_tenant_err = exc
            if tenants is None:
                raise last_tenant_err or RuntimeError("tenant API lookup failed")
            tenant_items = tenants.get("items")
            if not isinstance(tenant_items, list) or len(tenant_items) == 0:
                raise RuntimeError("tenant API returned no tenants")
            first = tenant_items[0]
            if not isinstance(first, dict):
                raise RuntimeError("tenant API returned invalid tenant item")
            tenant_id = str(first.get("id") or "").strip()
        if not tenant_id:
            raise RuntimeError("tenant API tenant item missing id")

        keycloak_domain = os.getenv("KEYCLOAK_DOMAIN", "keycloak.baseliner.online").strip()
        resolved_issuer = (
            (issuer_url or "").strip()
            or (os.getenv("CONTROL_TENANT_OIDC_ISSUER") or "").strip()
            or (os.getenv("CONTROL_OIDC_ISSUER") or "").strip()
            or f"https://{keycloak_domain}/realms/baseliner-control"
        )
        resolved_client_id = (
            (client_id or "").strip()
            or (os.getenv("CONTROL_TENANT_OIDC_CLIENT_ID") or "").strip()
            or "control-ui"
        )
        resolved_scopes = (
            (scopes or "").strip()
            or (os.getenv("CONTROL_TENANT_OIDC_SCOPES") or "").strip()
            or "openid profile email"
        )

        payload: dict[str, object] = {
            "enabled": True,
            "issuer_url": resolved_issuer,
            "client_id": resolved_client_id,
            "scopes": resolved_scopes,
            "email_claim": (email_claim or "").strip() or "email",
            "name_claim": (name_claim or "").strip() or "name",
            "groups_claim": (groups_claim or "").strip() or "groups",
            "allowed_domains": self._normalize_string_list(allowed_domains),
            "required_groups": self._normalize_string_list(required_groups),
            "role_mappings": {
                str(key).strip(): str(value).strip()
                for key, value in (role_mappings or {}).items()
                if str(key).strip() and str(value).strip()
            },
        }
        client_secret_value = (client_secret or "").strip()
        if client_secret_value:
            payload["client_secret"] = client_secret_value

        # Direct calls to api-* host can hit either /v1 (current) or /api/v1 (proxy-compat).
        try_paths = ["/v1", "/api/v1"]
        last_error: RuntimeError | None = None
        for prefix in try_paths:
            try:
                self._tenant_admin_request(
                    base_url=tenant_api_base_url,
                    path=f"{prefix}/admin/tenants/{tenant_id}/oidc",
                    method="PUT",
                    admin_key=admin_key,
                    host_header=tenant_api_host if self.control_tenant_api_origin else None,
                    body=payload,
                )
                last_error = None
                break
            except RuntimeError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error

        with self.lock:
            with self.db.session() as session:
                row = session.get(CPInstance, instance_id)
                if row is None:
                    raise LookupError("instance not found")
                labels = dict(row.labels_json or {})
                labels["auth.sso"] = "keycloak"
                labels["auth.oidc.enabled"] = "true"
                labels["auth.oidc.issuer"] = resolved_issuer
                labels["auth.oidc.client_id"] = resolved_client_id
                labels["tenant.id"] = tenant_id
                row.labels_json = labels
                events = list(row.recent_events_json or [])
                events.insert(
                    0,
                    {
                        "id": str(uuid4()),
                        "message": "Keycloak SSO enabled by control plane",
                        "timestamp": _now(),
                        "type": "sync",
                    },
                )
                row.recent_events_json = events[:20]
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="instance.keycloak.enable",
                        instance_id=row.id,
                        instance_name=row.customer,
                        timestamp=_now(),
                        metadata_json={
                            "reason": reason,
                            "force": "true" if force else "false",
                            "tenant_id": tenant_id,
                            "tenant_api_url": tenant_api_base_url,
                        },
                    )
                )
                session.add(
                    CPActivity(
                        id=str(uuid4()),
                        type="instance_sync",
                        message=f"{customer} keycloak SSO enabled",
                        timestamp=_now(),
                        instance_id=row.id,
                        revision=None,
                        channel=None,
                    )
                )

        allow_export = (os.getenv("CONTROL_ALLOW_ADMIN_KEY_EXPORT", "false").strip().lower()) in {
            "1",
            "true",
            "yes",
            "on",
        }
        exported_key: str | None = admin_key if (export_admin_key and allow_export) else None
        export_state = bool(export_admin_key and allow_export)
        export_note = (
            " Admin key export requested but blocked by CONTROL_ALLOW_ADMIN_KEY_EXPORT=false."
            if export_admin_key and not allow_export
            else ""
        )
        return EnableInstanceKeycloakResult(
            instanceId=instance_id,
            slug=slug,
            environment=environment,
            tenantApiUrl=tenant_api_base_url,
            tenantId=tenant_id,
            oidcEnabled=True,
            adminKeyExported=export_state,
            adminKey=exported_key,
            message=f"Keycloak SSO enabled for tenant {tenant_id}.{export_note}",
        )

    def delete_instance(
        self,
        instance_id: str,
        reason: str,
        keep_data: bool,
        actor: str = "operator@local",
        keep_database: bool = False,
        keep_dns: bool = False,
    ) -> dict[str, object]:
        with self.lock:
            with self.db.session() as session:
                instance = session.get(CPInstance, instance_id)
                if instance is None:
                    raise LookupError("instance not found")
                slug = instance.slug
                customer = instance.customer
                tenant_url = instance.tenant_url

            result = self.provisioning.destroy(
                slug=slug,
                base_url=tenant_url,
                keep_data=keep_data,
                keep_database=keep_database,
                keep_dns=keep_dns,
            )
            output_lines = [line for line in result.output.splitlines() if line.strip()]
            cmd_line = " ".join(result.command)
            logs = [f"executor: {cmd_line}", *self._format_steps(result.steps), *output_lines]
            if not result.ok:
                raise RuntimeError(result.error or "deprovision failed")

            with self.db.session() as session:
                instance = session.get(CPInstance, instance_id)
                if instance is None:
                    return {
                        "status": "deleted",
                        "instanceId": instance_id,
                        "slug": slug,
                        "logs": logs,
                    }

                placement = session.get(CPInstancePlacement, instance_id)
                if placement is not None:
                    node = session.get(CPNode, placement.node_id)
                    if node is not None and node.current_instances > 0:
                        node.current_instances -= 1
                    session.delete(placement)

                db_binding = session.get(CPInstanceDatabase, instance_id)
                if db_binding is not None:
                    session.delete(db_binding)

                audit_rows = session.scalars(
                    select(CPAuditEvent).where(CPAuditEvent.instance_id == instance_id)
                ).all()
                for row in audit_rows:
                    session.delete(row)

                activity_rows = session.scalars(
                    select(CPActivity).where(CPActivity.instance_id == instance_id)
                ).all()
                for row in activity_rows:
                    session.delete(row)

                job_rows = session.scalars(
                    select(CPProvisioningJob).where(
                        (CPProvisioningJob.instance_id == instance_id)
                        | (CPProvisioningJob.slug == instance.slug)
                    )
                ).all()
                for job in job_rows:
                    step_rows = session.scalars(
                        select(CPProvisioningJobStep).where(CPProvisioningJobStep.job_id == job.id)
                    ).all()
                    for step in step_rows:
                        session.delete(step)
                    session.delete(job)

                session.delete(instance)

                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="instance.deprovision",
                        instance_id=None,
                        instance_name=customer,
                        timestamp=_now(),
                        metadata_json={
                            "instance_id": instance_id,
                            "slug": slug,
                            "reason": reason,
                            "keep_data": str(keep_data).lower(),
                            "keep_database": str(keep_database).lower(),
                            "keep_dns": str(keep_dns).lower(),
                        },
                    )
                )
                session.add(
                    CPActivity(
                        id=str(uuid4()),
                        type="instance_sync",
                        message=f"{customer} deprovisioned",
                        timestamp=_now(),
                        instance_id=None,
                        revision=None,
                        channel=None,
                    )
                )
                return {"status": "deleted", "instanceId": instance_id, "slug": slug, "logs": logs}

    def library(self, item_type: str) -> list[LibraryItem]:
        normalized_type = _normalize_library_type(item_type)
        with self.db.session() as session:
            rows = session.scalars(
                select(CPLibraryItem).where(CPLibraryItem.type == normalized_type)
            ).all()
            return [self._library_item(session, row) for row in rows]

    def library_detail(self, item_type: str, item_id: str) -> LibraryItem:
        normalized_type = _normalize_library_type(item_type)
        with self.db.session() as session:
            row = session.get(CPLibraryItem, item_id)
            if row is not None and row.type == normalized_type:
                return self._library_item(session, row)

            fallback = session.scalars(
                select(CPLibraryItem)
                .where(CPLibraryItem.type == normalized_type)
                .order_by(CPLibraryItem.id.asc())
            ).first()
            if fallback is None:
                raise LookupError("library item not found")
            return self._library_item(session, fallback)

    @staticmethod
    def _library_default_language(item_type: str) -> str:
        return "powershell" if item_type == "script" else "generic"

    @staticmethod
    def _library_version_sha(
        content: str | None, explicit_sha: str | None, item_id: str, version: str
    ) -> str:
        if explicit_sha and explicit_sha.strip():
            return explicit_sha.strip()
        basis = content if isinstance(content, str) and content else f"{item_id}:{version}:{_now()}"
        return sha256(basis.encode("utf-8")).hexdigest()

    @staticmethod
    def _coerce_bool(value: object, default: bool) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes", "on"}:
                return True
            if normalized in {"false", "0", "no", "off"}:
                return False
        return default

    @staticmethod
    def _coerce_int(value: object) -> int | None:
        if value is None:
            return None
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                return None
            try:
                return int(normalized)
            except ValueError:
                return None
        return None

    @staticmethod
    def _extract_text(value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    def _resolve_script_ref(self, session, script_id: str | None, *, field_name: str) -> str | None:
        normalized = self._extract_text(script_id)
        if normalized is None:
            return None
        row = session.get(CPLibraryItem, normalized)
        if row is None or row.type != "script":
            raise ValueError(f"{field_name} references unknown script id: {normalized}")
        if row.deprecated:
            raise ValueError(f"{field_name} references deprecated script id: {normalized}")
        return normalized

    def _canonicalize_software_definition(
        self,
        session,
        *,
        source_type: str | None,
        winget_id: str | None,
        winget_source: str | None,
        winget_version: str | None,
        pre_install_script_id: str | None,
        post_install_script_id: str | None,
        uninstall_script_id: str | None,
        detect_script: str | None,
        install_script: str | None,
        uninstall_script: str | None,
        install_timeout_seconds: int | None,
        allow_upgrade: bool | None,
        definition_json: dict[str, object] | None,
    ) -> tuple[str, str | None, dict[str, object]]:
        base = dict(definition_json or {})
        install_obj = base.get("install")
        install_data = install_obj if isinstance(install_obj, dict) else {}
        winget_obj = base.get("winget")
        winget_data = winget_obj if isinstance(winget_obj, dict) else {}
        powershell_obj = base.get("powershell")
        powershell_data = powershell_obj if isinstance(powershell_obj, dict) else {}

        resolved_source = (
            self._extract_text(source_type)
            or self._extract_text(base.get("source_type"))
            or self._extract_text(base.get("sourceType"))
            or "winget"
        ).lower()
        if resolved_source not in {"winget", "powershell"}:
            raise ValueError("sourceType must be winget or powershell")

        ensure_value = (
            self._extract_text(install_data.get("ensure"))
            or self._extract_text(base.get("ensure"))
            or "present"
        ).lower()
        if ensure_value not in {"present", "absent"}:
            raise ValueError("install.ensure must be present or absent")

        resolved_allow_upgrade = (
            allow_upgrade
            if allow_upgrade is not None
            else self._coerce_bool(install_data.get("allow_upgrade"), True)
        )
        resolved_timeout = (
            install_timeout_seconds
            if install_timeout_seconds is not None
            else self._coerce_int(install_data.get("timeout_seconds"))
            or self._coerce_int(base.get("install_timeout_seconds"))
        )
        if resolved_timeout is not None and resolved_timeout <= 0:
            raise ValueError("installTimeoutSeconds must be > 0")

        resolved_pre_install_script = self._resolve_script_ref(
            session,
            self._extract_text(pre_install_script_id)
            or self._extract_text(install_data.get("pre_install_script_id"))
            or self._extract_text(base.get("pre_install_script_id")),
            field_name="preInstallScriptId",
        )
        resolved_post_install_script = self._resolve_script_ref(
            session,
            self._extract_text(post_install_script_id)
            or self._extract_text(install_data.get("post_install_script_id"))
            or self._extract_text(base.get("post_install_script_id")),
            field_name="postInstallScriptId",
        )
        resolved_uninstall_script_id = self._resolve_script_ref(
            session,
            self._extract_text(uninstall_script_id)
            or self._extract_text(install_data.get("uninstall_script_id"))
            or self._extract_text(base.get("uninstall_script_id")),
            field_name="uninstallScriptId",
        )

        resolved_winget_id = (
            self._extract_text(winget_id)
            or self._extract_text(winget_data.get("package_id"))
            or self._extract_text(base.get("winget_id"))
            or self._extract_text(base.get("wingetId"))
        )
        resolved_winget_source = (
            self._extract_text(winget_source)
            or self._extract_text(winget_data.get("source"))
            or self._extract_text(base.get("winget_source"))
        )
        resolved_winget_version = (
            self._extract_text(winget_version)
            or self._extract_text(winget_data.get("desired_version"))
            or self._extract_text(base.get("winget_version"))
        )
        desired_mode = "exact" if resolved_winget_version else "latest"

        resolved_detect_script = (
            self._extract_text(detect_script)
            or self._extract_text(powershell_data.get("detect_script"))
            or self._extract_text(base.get("detect_script"))
        )
        resolved_install_script = (
            self._extract_text(install_script)
            or self._extract_text(powershell_data.get("install_script"))
            or self._extract_text(base.get("ps_script"))
        )
        resolved_uninstall_script = (
            self._extract_text(uninstall_script)
            or self._extract_text(powershell_data.get("uninstall_script"))
            or self._extract_text(base.get("ps_uninstall_script"))
        )

        if resolved_source == "winget" and not resolved_winget_id:
            explicit_winget_config = any(
                value is not None
                for value in (
                    self._extract_text(source_type),
                    self._extract_text(winget_id),
                    self._extract_text(winget_source),
                    self._extract_text(winget_version),
                    self._extract_text(winget_data.get("package_id")),
                    self._extract_text(winget_data.get("source")),
                    self._extract_text(winget_data.get("desired_version")),
                )
            )
            if explicit_winget_config:
                raise ValueError("wingetId is required for winget software definitions")
        if resolved_source == "powershell":
            if not resolved_detect_script or not resolved_install_script:
                raise ValueError(
                    "detectScript and installScript are required for powershell software definitions"
                )
            if ensure_value == "absent" and not resolved_uninstall_script:
                raise ValueError(
                    "uninstallScript is required when ensure=absent for powershell software definitions"
                )

        canonical: dict[str, object] = {
            "schema_version": 2,
            "source_type": resolved_source,
            "install": {
                "ensure": ensure_value,
                "allow_upgrade": resolved_allow_upgrade,
                "timeout_seconds": resolved_timeout,
                "pre_install_script_id": resolved_pre_install_script,
                "post_install_script_id": resolved_post_install_script,
                "uninstall_script_id": resolved_uninstall_script_id,
            },
            "winget": {
                "package_id": resolved_winget_id,
                "source": resolved_winget_source,
                "desired_version_mode": desired_mode,
                "desired_version": resolved_winget_version,
            },
            "powershell": {
                "detect_script": resolved_detect_script,
                "install_script": resolved_install_script,
                "uninstall_script": resolved_uninstall_script,
            },
            "compat": {
                "sourceType": resolved_source,
                "winget_id": resolved_winget_id,
                "winget_source": resolved_winget_source,
                "winget_version": resolved_winget_version,
                "pre_install_script_id": resolved_pre_install_script,
                "post_install_script_id": resolved_post_install_script,
                "uninstall_script_id": resolved_uninstall_script_id,
                "detect_script": resolved_detect_script,
                "ps_script": resolved_install_script,
                "ps_uninstall_script": resolved_uninstall_script,
                "install_timeout_seconds": resolved_timeout,
                "allow_upgrade": resolved_allow_upgrade,
            },
        }
        return resolved_source, resolved_winget_id, canonical

    @staticmethod
    def _failure_summary_from_signal(
        signal_key: str, signal_value: dict[str, object] | str | int | float | bool | None
    ) -> str:
        if isinstance(signal_value, dict):
            reason = (
                signal_value.get("reason")
                or signal_value.get("error")
                or signal_value.get("message")
            )
            if isinstance(reason, str) and reason.strip():
                return reason.strip()
            exit_code = signal_value.get("exit_code")
            stderr_tail = signal_value.get("stderr_tail")
            if exit_code is not None:
                if isinstance(stderr_tail, str) and stderr_tail.strip():
                    snippet = stderr_tail.strip()
                    return f"{signal_key} failed (exit_code={exit_code}): {snippet[:240]}"
                return f"{signal_key} failed (exit_code={exit_code})"
            return f"{signal_key} failed"
        if isinstance(signal_value, str) and signal_value.strip():
            return signal_value.strip()[:280]
        if signal_value is not None:
            return f"{signal_key}: {signal_value}"
        return f"{signal_key} failed"

    @staticmethod
    def _library_row_metadata(row: CPLibraryItem) -> tuple[str | None, list[str]]:
        versions_json = row.versions_json or []
        if not versions_json:
            return None, []
        latest = versions_json[-1]
        description = latest.get("description")
        tags = latest.get("tags")
        parsed_tags: list[str] = []
        if isinstance(tags, list):
            parsed_tags = [str(item).strip() for item in tags if str(item).strip()]
        return (
            str(description) if isinstance(description, str) and description.strip() else None
        ), parsed_tags

    def create_library_item(
        self,
        *,
        item_type: str,
        name: str,
        support_tier: str,
        description: str | None,
        deprecated: bool,
        tags: list[str],
        version: str,
        status: str,
        sha256_value: str | None,
        notes: str | None,
        content: str | None,
        language: str | None,
        source_type: str | None = None,
        winget_id: str | None = None,
        winget_source: str | None = None,
        winget_version: str | None = None,
        pre_install_script_id: str | None = None,
        post_install_script_id: str | None = None,
        uninstall_script_id: str | None = None,
        detect_script: str | None = None,
        install_script: str | None = None,
        uninstall_script: str | None = None,
        install_timeout_seconds: int | None = None,
        allow_upgrade: bool | None = None,
        definition_json: dict[str, object] | None = None,
        actor: str = "operator@local",
    ) -> LibraryItem:
        normalized_type = _normalize_library_type(item_type)
        normalized_name = name.strip()
        normalized_tags = [tag.strip() for tag in tags if tag.strip()]
        with self.lock:
            with self.db.session() as session:
                base = normalized_name.lower().replace(" ", "-")
                slug = "".join(ch for ch in base if ch.isalnum() or ch in {"-", "_"})
                slug = slug.strip("-_") or uuid4().hex[:8]
                item_id = f"{normalized_type}-{slug}"
                if session.get(CPLibraryItem, item_id) is not None:
                    item_id = f"{normalized_type}-{slug}-{uuid4().hex[:6]}"
                created_at = _now()
                resolved_source_type: str | None = (source_type or "").strip() or None
                resolved_winget_id: str | None = (winget_id or "").strip() or None
                resolved_definition_json = dict(definition_json or {})
                if normalized_type == "software":
                    (
                        resolved_source_type,
                        resolved_winget_id,
                        resolved_definition_json,
                    ) = self._canonicalize_software_definition(
                        session,
                        source_type=source_type,
                        winget_id=winget_id,
                        winget_source=winget_source,
                        winget_version=winget_version,
                        pre_install_script_id=pre_install_script_id,
                        post_install_script_id=post_install_script_id,
                        uninstall_script_id=uninstall_script_id,
                        detect_script=detect_script,
                        install_script=install_script,
                        uninstall_script=uninstall_script,
                        install_timeout_seconds=install_timeout_seconds,
                        allow_upgrade=allow_upgrade,
                        definition_json=definition_json,
                    )
                compat_raw = resolved_definition_json.get("compat")
                compat: dict[str, object] = dict(compat_raw) if isinstance(compat_raw, dict) else {}
                entry = {
                    "id": f"{item_id}:{version}",
                    "version": version,
                    "createdAt": created_at,
                    "status": status,
                    "sha256": self._library_version_sha(content, sha256_value, item_id, version),
                    "notes": notes,
                    "content": content,
                    "language": (language or self._library_default_language(normalized_type)),
                    "sourceType": resolved_source_type,
                    "wingetId": resolved_winget_id,
                    "wingetSource": self._extract_text(compat.get("winget_source")),
                    "wingetVersion": self._extract_text(compat.get("winget_version")),
                    "preInstallScriptId": self._extract_text(compat.get("pre_install_script_id")),
                    "postInstallScriptId": self._extract_text(compat.get("post_install_script_id")),
                    "uninstallScriptId": self._extract_text(compat.get("uninstall_script_id")),
                    "detectScript": self._extract_text(compat.get("detect_script")),
                    "installScript": self._extract_text(compat.get("ps_script")),
                    "uninstallScript": self._extract_text(compat.get("ps_uninstall_script")),
                    "installTimeoutSeconds": self._coerce_int(
                        compat.get("install_timeout_seconds")
                    ),
                    "allowUpgrade": self._coerce_bool(compat.get("allow_upgrade"), True),
                    "definitionJson": resolved_definition_json,
                    "description": description,
                    "tags": normalized_tags,
                }
                row = CPLibraryItem(
                    id=item_id,
                    name=normalized_name,
                    type=normalized_type,
                    support_tier=support_tier,
                    deprecated=deprecated,
                    latest_version=version,
                    versions_json=[entry],
                )
                session.add(row)
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="library.item.create",
                        instance_id=None,
                        instance_name=None,
                        timestamp=created_at,
                        metadata_json={"id": item_id, "type": normalized_type, "version": version},
                    )
                )
                if normalized_type == "software":
                    self._ensure_software_validation_record(
                        session,
                        item_id=item_id,
                        version=version,
                    )
                return self._library_item(session, row)

    def update_library_item(
        self,
        *,
        item_type: str,
        item_id: str,
        name: str | None = None,
        support_tier: str | None = None,
        description: str | None = None,
        deprecated: bool | None = None,
        tags: list[str] | None = None,
        actor: str = "operator@local",
    ) -> LibraryItem:
        normalized_type = _normalize_library_type(item_type)
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPLibraryItem, item_id)
                if row is None or row.type != normalized_type:
                    raise LookupError("library item not found")
                if name is not None and name.strip():
                    row.name = name.strip()
                if support_tier is not None:
                    row.support_tier = support_tier
                if deprecated is not None:
                    row.deprecated = deprecated
                current_description, current_tags = self._library_row_metadata(row)
                next_description = (
                    current_description if description is None else description.strip() or None
                )
                next_tags = (
                    current_tags if tags is None else [tag.strip() for tag in tags if tag.strip()]
                )
                if row.versions_json:
                    updated_versions = [dict(entry) for entry in row.versions_json]
                    updated_versions[-1]["description"] = next_description
                    updated_versions[-1]["tags"] = next_tags
                    row.versions_json = updated_versions
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="library.item.update",
                        instance_id=None,
                        instance_name=None,
                        timestamp=_now(),
                        metadata_json={"id": item_id, "type": normalized_type},
                    )
                )
                return self._library_item(session, row)

    def create_library_version(
        self,
        *,
        item_type: str,
        item_id: str,
        version: str,
        status: str,
        sha256_value: str | None = None,
        notes: str | None = None,
        content: str | None = None,
        language: str | None = None,
        source_type: str | None = None,
        winget_id: str | None = None,
        winget_source: str | None = None,
        winget_version: str | None = None,
        pre_install_script_id: str | None = None,
        post_install_script_id: str | None = None,
        uninstall_script_id: str | None = None,
        detect_script: str | None = None,
        install_script: str | None = None,
        uninstall_script: str | None = None,
        install_timeout_seconds: int | None = None,
        allow_upgrade: bool | None = None,
        definition_json: dict[str, object] | None = None,
        actor: str = "operator@local",
    ) -> LibraryItem:
        normalized_type = _normalize_library_type(item_type)
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPLibraryItem, item_id)
                if row is None or row.type != normalized_type:
                    raise LookupError("library item not found")
                self._normalize_legacy_latest_seed(session, row)
                if any(entry.get("version") == version for entry in (row.versions_json or [])):
                    raise ValueError("version already exists")
                description, tags = self._library_row_metadata(row)
                created_at = _now()
                resolved_source_type: str | None = (source_type or "").strip() or None
                resolved_winget_id: str | None = (winget_id or "").strip() or None
                resolved_definition_json = dict(definition_json or {})
                if normalized_type == "software":
                    (
                        resolved_source_type,
                        resolved_winget_id,
                        resolved_definition_json,
                    ) = self._canonicalize_software_definition(
                        session,
                        source_type=source_type,
                        winget_id=winget_id,
                        winget_source=winget_source,
                        winget_version=winget_version,
                        pre_install_script_id=pre_install_script_id,
                        post_install_script_id=post_install_script_id,
                        uninstall_script_id=uninstall_script_id,
                        detect_script=detect_script,
                        install_script=install_script,
                        uninstall_script=uninstall_script,
                        install_timeout_seconds=install_timeout_seconds,
                        allow_upgrade=allow_upgrade,
                        definition_json=definition_json,
                    )
                compat_raw = resolved_definition_json.get("compat")
                compat: dict[str, object] = dict(compat_raw) if isinstance(compat_raw, dict) else {}
                next_entry = {
                    "id": f"{item_id}:{version}",
                    "version": version,
                    "createdAt": created_at,
                    "status": status,
                    "sha256": self._library_version_sha(content, sha256_value, item_id, version),
                    "notes": notes,
                    "content": content,
                    "language": (language or self._library_default_language(normalized_type)),
                    "sourceType": resolved_source_type,
                    "wingetId": resolved_winget_id,
                    "wingetSource": self._extract_text(compat.get("winget_source")),
                    "wingetVersion": self._extract_text(compat.get("winget_version")),
                    "preInstallScriptId": self._extract_text(compat.get("pre_install_script_id")),
                    "postInstallScriptId": self._extract_text(compat.get("post_install_script_id")),
                    "uninstallScriptId": self._extract_text(compat.get("uninstall_script_id")),
                    "detectScript": self._extract_text(compat.get("detect_script")),
                    "installScript": self._extract_text(compat.get("ps_script")),
                    "uninstallScript": self._extract_text(compat.get("ps_uninstall_script")),
                    "installTimeoutSeconds": self._coerce_int(
                        compat.get("install_timeout_seconds")
                    ),
                    "allowUpgrade": self._coerce_bool(compat.get("allow_upgrade"), True),
                    "definitionJson": resolved_definition_json,
                    "description": description,
                    "tags": tags,
                }
                row.versions_json = [*row.versions_json, next_entry]
                row.latest_version = version
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="library.version.create",
                        instance_id=None,
                        instance_name=None,
                        timestamp=created_at,
                        metadata_json={"id": item_id, "type": normalized_type, "version": version},
                    )
                )
                if normalized_type == "software":
                    self._ensure_software_validation_record(
                        session,
                        item_id=item_id,
                        version=version,
                    )
                return self._library_item(session, row)

    def set_library_latest(
        self,
        *,
        item_type: str,
        item_id: str,
        version: str,
        actor: str = "operator@local",
    ) -> LibraryItem:
        normalized_type = _normalize_library_type(item_type)
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPLibraryItem, item_id)
                if row is None or row.type != normalized_type:
                    raise LookupError("library item not found")
                self._normalize_legacy_latest_seed(session, row)
                if not any(entry.get("version") == version for entry in (row.versions_json or [])):
                    raise ValueError("version not found")
                row.latest_version = version
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="library.latest.set",
                        instance_id=None,
                        instance_name=None,
                        timestamp=_now(),
                        metadata_json={"id": item_id, "type": normalized_type, "version": version},
                    )
                )
                return self._library_item(session, row)

    def delete_library_item(
        self, *, item_type: str, item_id: str, actor: str = "operator@local"
    ) -> None:
        normalized_type = _normalize_library_type(item_type)
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPLibraryItem, item_id)
                if row is None or row.type != normalized_type:
                    raise LookupError("library item not found")
                session.delete(row)
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="library.item.delete",
                        instance_id=None,
                        instance_name=None,
                        timestamp=_now(),
                        metadata_json={"id": item_id, "type": normalized_type},
                    )
                )

    def library_impact(self, *, item_type: str, item_id: str) -> LibraryImpactSummary:
        normalized_type = _normalize_library_type(item_type)
        revisions: list[LibraryImpactRevision] = []
        with self.db.session() as session:
            rows = session.scalars(
                select(CPFeedRevision).order_by(CPFeedRevision.published_at.desc())
            ).all()
        for row in rows:
            bundle = row.software_json if normalized_type == "software" else row.scripts_json
            referenced = False
            for entry in bundle or []:
                if not isinstance(entry, dict):
                    continue
                if str(entry.get("id", "")).strip() == item_id:
                    referenced = True
                    break
            if referenced:
                revisions.append(
                    LibraryImpactRevision(
                        revision=row.revision,
                        channel=row.channel,  # type: ignore[arg-type]
                        status=row.status,  # type: ignore[arg-type]
                        publishedAt=row.published_at,
                    )
                )
        return LibraryImpactSummary(
            itemId=item_id,
            itemType=normalized_type,  # type: ignore[arg-type]
            referenceCount=len(revisions),
            revisions=revisions,
        )

    @staticmethod
    def validate_script_content(content: str) -> ScriptValidationResult:
        lower = content.lower()
        warnings: list[str] = []
        errors: list[str] = []

        warning_patterns = [
            "invoke-expression",
            "downloadstring(",
            "set-executionpolicy bypass",
            "start-process",
            "remove-item -recurse -force",
        ]
        error_patterns = [
            "rm -rf /",
            "shutdown -s",
            ":(){ :|:& };:",
        ]
        for pattern in warning_patterns:
            if pattern in lower:
                warnings.append(f"Contains risky pattern: {pattern}")
        for pattern in error_patterns:
            if pattern in lower:
                errors.append(f"Contains blocked pattern: {pattern}")
        if len(content) > 100000:
            warnings.append("Large script body (>100KB) may slow review/publish.")
        return ScriptValidationResult(
            warnings=warnings,
            errors=errors,
            sha256=sha256(content.encode("utf-8")).hexdigest(),
        )

    @staticmethod
    def _validation_transition_allowed(current: str, nxt: str) -> bool:
        allowed: dict[str, set[str]] = {
            "pending": {"pending", "in_testing", "validated", "rejected"},
            "in_testing": {"in_testing", "validated", "rejected"},
            "validated": {"validated", "revoked", "rejected"},
            "rejected": {"rejected", "in_testing", "validated"},
            "revoked": {"revoked", "in_testing", "validated"},
        }
        return nxt in allowed.get(current, set())

    @staticmethod
    def _is_placeholder_library_name(name: str) -> bool:
        return bool(re.match(r"^\s*(validation-seed-|test-|placeholder-)", name, flags=re.I))

    def _validation_evidence(self, session, validation_id: str) -> list[SoftwareValidationEvidence]:
        rows = session.scalars(
            select(CPLibrarySoftwareValidationEvidence)
            .where(CPLibrarySoftwareValidationEvidence.validation_id == validation_id)
            .order_by(CPLibrarySoftwareValidationEvidence.collected_at.desc())
        ).all()
        return [
            SoftwareValidationEvidence(
                id=row.id,
                signalKey=row.signal_key,
                signalValue=row.signal_value_json,
                signalLevel=row.signal_level,  # type: ignore[arg-type]
                source=row.source,  # type: ignore[arg-type]
                collectedAt=row.collected_at,
            )
            for row in rows
        ]

    def _validation_history(self, session, validation_id: str) -> list[SoftwareValidationHistory]:
        rows = session.scalars(
            select(CPLibrarySoftwareValidationHistory)
            .where(CPLibrarySoftwareValidationHistory.validation_id == validation_id)
            .order_by(CPLibrarySoftwareValidationHistory.created_at.desc())
        ).all()
        return [
            SoftwareValidationHistory(
                id=row.id,
                fromStatus=row.from_status,  # type: ignore[arg-type]
                toStatus=row.to_status,  # type: ignore[arg-type]
                reason=row.reason,
                actor=row.actor,
                correlationId=row.correlation_id,
                createdAt=row.created_at,
            )
            for row in rows
        ]

    def get_software_validation(self, *, item_id: str, version: str) -> SoftwareValidationRecord:
        with self.db.session() as session:
            item = session.get(CPLibraryItem, item_id)
            if item is None or item.type != "software":
                raise LookupError("library item not found")
            resolved_version = version
            version_entry = next(
                (entry for entry in (item.versions_json or []) if entry.get("version") == version),
                None,
            )
            if version_entry is None:
                pinned_latest = str(item.latest_version or "").strip()
                if pinned_latest and pinned_latest == version and pinned_latest.lower() != "latest":
                    legacy_entry = next(
                        (
                            entry
                            for entry in (item.versions_json or [])
                            if str(entry.get("version", "")).strip().lower() == "latest"
                        ),
                        None,
                    )
                    if legacy_entry is not None:
                        version_entry = legacy_entry
                        resolved_version = "latest"
            if version_entry is None:
                raise LookupError("version not found")
            validation = self._ensure_software_validation_record(
                session,
                item_id=item_id,
                version=resolved_version,
            )
            evidence = self._validation_evidence(session, validation.id)
            latest_fail = next(
                (entry for entry in evidence if str(entry.signalLevel).strip().lower() == "fail"),
                None,
            )
            failure_summary = (
                self._failure_summary_from_signal(latest_fail.signalKey, latest_fail.signalValue)
                if latest_fail is not None
                else None
            )
            return SoftwareValidationRecord(
                id=validation.id,
                itemId=item.id,
                version=version,
                versionId=validation.software_version_id,
                status=validation.status,  # type: ignore[arg-type]
                validationProfile=validation.validation_profile,
                decisionSummary=validation.decision_summary,
                decidedBy=validation.decided_by,
                decidedAt=validation.decided_at,
                createdAt=validation.created_at,
                updatedAt=validation.updated_at,
                failureSummary=failure_summary,
                latestFailSignal=(
                    {
                        "signalKey": latest_fail.signalKey,
                        "signalValue": latest_fail.signalValue,
                        "signalLevel": latest_fail.signalLevel,
                        "source": latest_fail.source,
                        "collectedAt": latest_fail.collectedAt,
                    }
                    if latest_fail is not None
                    else None
                ),
                evidence=evidence,
                history=self._validation_history(session, validation.id),
            )

    def update_software_validation(
        self,
        *,
        item_id: str,
        version: str,
        status: str,
        validation_profile: str | None,
        decision_summary: str | None,
        reason: str | None,
        correlation_id: str | None,
        actor: str = "operator@local",
    ) -> SoftwareValidationRecord:
        next_status = status.strip().lower()
        with self.lock:
            with self.db.session() as session:
                item = session.get(CPLibraryItem, item_id)
                if item is None or item.type != "software":
                    raise LookupError("library item not found")
                self._normalize_legacy_latest_seed(session, item)
                if not any(entry.get("version") == version for entry in (item.versions_json or [])):
                    raise LookupError("version not found")
                validation = self._ensure_software_validation_record(
                    session,
                    item_id=item_id,
                    version=version,
                )
                current_status = str(validation.status).strip().lower()
                if not self._validation_transition_allowed(current_status, next_status):
                    raise ValueError(f"invalid transition: {current_status} -> {next_status}")
                if next_status == "validated" and self._is_placeholder_library_name(item.name):
                    raise ValueError(
                        "placeholder library item names cannot be marked validated; "
                        "rename to real customer-facing software name first"
                    )
                now = _now()
                validation.status = next_status
                validation.validation_profile = (
                    validation.validation_profile
                    if validation_profile is None
                    else validation_profile.strip() or None
                )
                validation.decision_summary = (
                    validation.decision_summary
                    if decision_summary is None
                    else decision_summary.strip() or None
                )
                if next_status in {"validated", "rejected", "revoked"}:
                    validation.decided_by = actor
                    validation.decided_at = now
                validation.updated_at = now
                session.add(
                    CPLibrarySoftwareValidationHistory(
                        id=str(uuid4()),
                        validation_id=validation.id,
                        from_status=current_status,
                        to_status=next_status,
                        reason=(reason or "").strip() or None,
                        actor=actor,
                        correlation_id=(correlation_id or "").strip() or None,
                        created_at=now,
                    )
                )
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="library.software.validation.updated",
                        instance_id=None,
                        instance_name=None,
                        timestamp=now,
                        metadata_json={
                            "item_id": item_id,
                            "version": version,
                            "from": current_status,
                            "to": next_status,
                        },
                    )
                )
            return self.get_software_validation(item_id=item_id, version=version)

    def add_software_validation_evidence(
        self,
        *,
        item_id: str,
        version: str,
        signal_key: str,
        signal_value: dict[str, object] | str | int | float | bool | None,
        signal_level: str,
        source: str,
        collected_at: str | None = None,
        actor: str = "operator@local",
    ) -> SoftwareValidationRecord:
        with self.lock:
            with self.db.session() as session:
                item = session.get(CPLibraryItem, item_id)
                if item is None or item.type != "software":
                    raise LookupError("library item not found")
                self._normalize_legacy_latest_seed(session, item)
                if not any(entry.get("version") == version for entry in (item.versions_json or [])):
                    raise LookupError("version not found")
                validation = self._ensure_software_validation_record(
                    session,
                    item_id=item_id,
                    version=version,
                )
                now = _now()
                session.add(
                    CPLibrarySoftwareValidationEvidence(
                        id=str(uuid4()),
                        validation_id=validation.id,
                        signal_key=signal_key.strip(),
                        signal_value_json=signal_value,
                        signal_level=signal_level.strip().lower() or "info",
                        source=source.strip().lower() or "manual",
                        collected_at=collected_at or now,
                    )
                )
                validation.updated_at = now
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="library.software.validation.evidence.added",
                        instance_id=None,
                        instance_name=None,
                        timestamp=now,
                        metadata_json={
                            "item_id": item_id,
                            "version": version,
                            "signal": signal_key.strip(),
                        },
                    )
                )
            return self.get_software_validation(item_id=item_id, version=version)

    def software_validation_queue(
        self, *, status_filter: str | None = None, search: str | None = None
    ) -> list[SoftwareValidationQueueItem]:
        normalized_status = (status_filter or "").strip().lower()
        q = (search or "").strip().lower()
        queue: list[SoftwareValidationQueueItem] = []
        with self.db.session() as session:
            rows = session.scalars(
                select(CPLibraryItem)
                .where(CPLibraryItem.type == "software")
                .order_by(CPLibraryItem.name.asc())
            ).all()
            for row in rows:
                validations = self._software_validation_by_version_id(session, row.id)
                emitted_versions: set[str] = set()
                pinned_latest = str(row.latest_version or "").strip()
                for version_entry in row.versions_json or []:
                    raw_version = str(version_entry.get("version", "")).strip()
                    if not raw_version:
                        continue

                    # Legacy software entries are often seeded at version="latest".
                    # If latest_version has since been pinned to a concrete semantic version,
                    # render queue rows against the pinned version while retaining fallback to
                    # the original legacy validation record if needed.
                    display_version = raw_version
                    validation_candidates: list[str] = [raw_version]
                    if (
                        raw_version == "latest"
                        and pinned_latest
                        and pinned_latest.lower() != "latest"
                    ):
                        display_version = pinned_latest
                        validation_candidates = [display_version, raw_version]

                    if display_version in emitted_versions:
                        continue
                    emitted_versions.add(display_version)

                    validation = None
                    version_id = self._library_version_id(row.id, display_version)
                    for candidate in validation_candidates:
                        candidate_version_id = self._library_version_id(row.id, candidate)
                        validation = validations.get(candidate_version_id)
                        if validation is not None:
                            version_id = candidate_version_id
                            break

                    effective_status = (
                        str(validation.status).strip().lower()
                        if validation is not None
                        else "pending"
                    )
                    if normalized_status and effective_status != normalized_status:
                        continue
                    if (
                        q
                        and q not in row.name.lower()
                        and q not in row.id.lower()
                        and q not in display_version.lower()
                    ):
                        continue
                    latest_evidence = None
                    if validation is not None:
                        latest_evidence = session.scalars(
                            select(CPLibrarySoftwareValidationEvidence.collected_at)
                            .where(
                                CPLibrarySoftwareValidationEvidence.validation_id == validation.id
                            )
                            .order_by(CPLibrarySoftwareValidationEvidence.collected_at.desc())
                        ).first()
                    fail_entries = []
                    if validation is not None:
                        fail_entries = session.scalars(
                            select(CPLibrarySoftwareValidationEvidence)
                            .where(
                                CPLibrarySoftwareValidationEvidence.validation_id == validation.id,
                                CPLibrarySoftwareValidationEvidence.signal_level == "fail",
                            )
                            .order_by(CPLibrarySoftwareValidationEvidence.collected_at.desc())
                        ).all()
                    failure_summary = None
                    if fail_entries:
                        latest_fail = fail_entries[0]
                        failure_summary = self._failure_summary_from_signal(
                            latest_fail.signal_key,
                            latest_fail.signal_value_json,
                        )
                    queue.append(
                        SoftwareValidationQueueItem(
                            itemId=row.id,
                            itemName=row.name,
                            version=display_version,
                            versionId=version_id,
                            sourceType=str(version_entry.get("sourceType") or "winget"),
                            supportTier=row.support_tier,  # type: ignore[arg-type]
                            status=effective_status,  # type: ignore[arg-type]
                            latestEvidenceAt=latest_evidence,
                            decidedAt=(validation.decided_at if validation is not None else None),
                            decidedBy=(validation.decided_by if validation is not None else None),
                            summary=(
                                validation.decision_summary if validation is not None else None
                            ),
                            failureSummary=failure_summary,
                            failSignalCount=len(fail_entries),
                        )
                    )
        queue.sort(
            key=lambda item: (item.status, item.itemName.lower(), item.version), reverse=False
        )
        return queue

    def software_validation_history(
        self, *, item_id: str, version: str
    ) -> list[SoftwareValidationHistory]:
        record = self.get_software_validation(item_id=item_id, version=version)
        return record.history

    def revisions(self, channel: str | None) -> list[FeedRevision]:
        with self.db.session() as session:
            rows = session.scalars(select(CPFeedRevision)).all()
        items = [
            FeedRevision(
                revision=row.revision,
                channel=row.channel,
                publishedAt=row.published_at,
                notes=row.notes,
                scriptsCount=row.scripts_count,
                softwareCount=row.software_count,
                status=row.status,
            )
            for row in rows
        ]
        if channel:
            items = [item for item in items if item.channel == channel]
        items.sort(key=lambda item: item.publishedAt, reverse=True)
        return items

    def revision_detail(self, channel: str, revision: str) -> FeedRevisionDetail:
        with self.db.session() as session:
            row = session.get(CPFeedRevision, revision)
            if row is not None and row.channel == channel:
                return self._revision_detail(row)
            fallback = session.scalars(
                select(CPFeedRevision).order_by(CPFeedRevision.published_at.desc())
            ).first()
            if fallback is None:
                raise LookupError("revision not found")
            return self._revision_detail(fallback)

    def create_revision(
        self, channel: str, notes: str, scripts_count: int, software_count: int
    ) -> str:
        with self.lock:
            revision = f"draft-{datetime.now(tz=UTC).strftime('%Y%m%d-%H%M%S')}"
            with self.db.session() as session:
                scripts = [
                    self._library_item(session, row).model_dump()
                    for row in session.scalars(
                        select(CPLibraryItem).where(CPLibraryItem.type == "script")
                    ).all()
                ]
                software = [
                    self._library_item(session, row).model_dump()
                    for row in session.scalars(
                        select(CPLibraryItem).where(CPLibraryItem.type == "software")
                    ).all()
                ]
                session.add(
                    CPFeedRevision(
                        revision=revision,
                        channel=channel,
                        published_at=_now(),
                        notes=notes,
                        scripts_count=scripts_count,
                        software_count=software_count,
                        status="draft",
                        signature="pending",
                        scripts_json=scripts,
                        software_json=software,
                        download_url=None,
                    )
                )
            return revision

    def _publish_guardrail_issues(
        self, session, row: CPFeedRevision
    ) -> tuple[list[PublishGuardrailIssue], int]:
        issues: list[PublishGuardrailIssue] = []
        blocked_unvalidated = 0
        for item_type, bundle in (("script", row.scripts_json), ("software", row.software_json)):
            for entry in bundle or []:
                if not isinstance(entry, dict):
                    continue
                item_id = str(entry.get("id", "")).strip()
                if not item_id:
                    continue
                name = str(entry.get("name", item_id)).strip() or item_id
                latest_status = str(entry.get("latestStatus", "")).strip().lower()
                is_deprecated = bool(entry.get("deprecated"))
                if is_deprecated:
                    issues.append(
                        PublishGuardrailIssue(
                            itemType=item_type,  # type: ignore[arg-type]
                            itemId=item_id,
                            name=name,
                            severity="error",
                            reason="Item is marked deprecated.",
                        )
                    )
                if latest_status and latest_status != "published":
                    issues.append(
                        PublishGuardrailIssue(
                            itemType=item_type,  # type: ignore[arg-type]
                            itemId=item_id,
                            name=name,
                            severity="error",
                            reason=f"Latest status is {latest_status}, not published.",
                        )
                    )
                if item_type == "software":
                    latest_version = str(entry.get("latestVersion", "")).strip()
                    if latest_version:
                        version_id = self._library_version_id(item_id, latest_version)
                        validation = session.scalars(
                            select(CPLibrarySoftwareValidation).where(
                                CPLibrarySoftwareValidation.software_version_id == version_id
                            )
                        ).first()
                        validation_status = (
                            str(validation.status).strip().lower()
                            if validation is not None
                            else "pending"
                        )
                        if validation_status != "validated":
                            blocked_unvalidated += 1
                            issues.append(
                                PublishGuardrailIssue(
                                    itemType=item_type,  # type: ignore[arg-type]
                                    itemId=item_id,
                                    name=name,
                                    severity="error",
                                    reason=(
                                        "Latest version "
                                        f"{latest_version} is not validated "
                                        f"(status: {validation_status})."
                                    ),
                                )
                            )
        return issues, blocked_unvalidated

    def revision_publish_preflight(self, revision: str) -> PublishRevisionPreflight:
        with self.db.session() as session:
            row = session.get(CPFeedRevision, revision)
            if row is None:
                raise LookupError("revision not found")
            issues, blocked_unvalidated_count = self._publish_guardrail_issues(session, row)
            return PublishRevisionPreflight(
                revision=row.revision,
                channel=row.channel,  # type: ignore[arg-type]
                blocked=any(item.severity == "error" for item in issues),
                issues=issues,
                blockedUnvalidatedCount=blocked_unvalidated_count,
            )

    def publish_revision(
        self,
        revision: str,
        actor: str = "publisher@local",
        *,
        force: bool = False,
        reason: str | None = None,
    ) -> PublishRevisionPreflight:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPFeedRevision, revision)
                if row is None:
                    raise LookupError("revision not found")
                issues, blocked_unvalidated_count = self._publish_guardrail_issues(session, row)
                blocked = any(item.severity == "error" for item in issues)
                is_stable_channel = str(row.channel).strip().lower() == "stable"
                preflight = PublishRevisionPreflight(
                    revision=row.revision,
                    channel=row.channel,  # type: ignore[arg-type]
                    blocked=blocked,
                    issues=issues,
                    blockedUnvalidatedCount=blocked_unvalidated_count,
                )
                if is_stable_channel and blocked_unvalidated_count > 0:
                    session.add(
                        CPAuditEvent(
                            id=str(uuid4()),
                            actor=actor,
                            action="feed.publish_blocked_unvalidated",
                            instance_id=None,
                            instance_name=None,
                            timestamp=_now(),
                            metadata_json={
                                "channel": row.channel,
                                "revision": row.revision,
                                "blocked_unvalidated": str(blocked_unvalidated_count),
                            },
                        )
                    )
                    session.commit()
                    raise ValueError("stable channel blocked: unvalidated software in revision")
                if blocked and not force:
                    session.add(
                        CPAuditEvent(
                            id=str(uuid4()),
                            actor=actor,
                            action="feed.publish_blocked",
                            instance_id=None,
                            instance_name=None,
                            timestamp=_now(),
                            metadata_json={
                                "channel": row.channel,
                                "revision": row.revision,
                                "issues": str(len(issues)),
                            },
                        )
                    )
                    session.commit()
                    raise ValueError("revision blocked by publish guardrails")
                if blocked and force:
                    if is_stable_channel and blocked_unvalidated_count > 0:
                        raise ValueError("stable channel cannot force publish unvalidated software")
                    session.add(
                        CPAuditEvent(
                            id=str(uuid4()),
                            actor=actor,
                            action="feed.publish_override",
                            instance_id=None,
                            instance_name=None,
                            timestamp=_now(),
                            metadata_json={
                                "channel": row.channel,
                                "revision": row.revision,
                                "issues": str(len(issues)),
                                "reason": (reason or "").strip(),
                            },
                        )
                    )
                row.published_at = _now()
                export_config = self._feed_export_config()
                if not export_config.private_key.strip():
                    raise RuntimeError(
                        "CONTROL_FEED_PRIVATE_KEY must be configured to publish feed revisions"
                    )
                signature, download_url = publish_feed_revision_artifacts(
                    row,
                    config=export_config,
                )
                row.status = "published"
                row.signature = f"ed25519:{signature}"
                row.download_url = download_url
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="feed.publish",
                        instance_id=None,
                        instance_name=None,
                        timestamp=_now(),
                        metadata_json={"channel": row.channel, "revision": row.revision},
                    )
                )
                session.add(
                    CPActivity(
                        id=str(uuid4()),
                        type="feed_publish",
                        message=f"Published {row.channel} revision {row.revision}",
                        timestamp=_now(),
                        channel=row.channel,
                        revision=row.revision,
                        instance_id=None,
                    )
                )
                return preflight

    def _feed_base_url(self) -> str:
        return self.feed_public_base_url.strip().rstrip("/")

    def _feed_export_config(self) -> FeedExportConfig:
        return FeedExportConfig(
            public_base_url=self._feed_base_url(),
            local_export_dir=self.feed_local_export_dir,
            private_key=self.feed_private_key,
            gcs_bucket=self.feed_gcs_bucket,
            gcs_prefix=self.feed_gcs_prefix,
            gcs_project=self.feed_gcs_project,
            gcs_impersonate_service_account=self.feed_gcs_impersonate_service_account,
        )

    def _verify_published_revision(
        self, *, channel: str, revision: str, published: bool
    ) -> FeedRevisionVerifyResult:
        if not published:
            return FeedRevisionVerifyResult(
                revision=revision,
                channel=channel,  # type: ignore[arg-type]
                verified=False,
                reason="revision is not published",
            )
        base_url = self._feed_base_url()
        headers = {"Accept": "application/json"}
        meta_url = f"{base_url}/{channel}/latest.meta"
        bundle_url = f"{base_url}/{channel}/latest.json"
        try:
            meta_request = Request(meta_url, headers=headers, method="GET")
            with urlopen(meta_request, timeout=10) as response:
                meta_payload = json.loads(response.read().decode("utf-8"))
            bundle_request = Request(bundle_url, headers=headers, method="GET")
            with urlopen(bundle_request, timeout=15) as response:
                bundle_payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, json.JSONDecodeError) as exc:
            return FeedRevisionVerifyResult(
                revision=revision,
                channel=channel,  # type: ignore[arg-type]
                verified=False,
                reason=f"publisher check failed: {exc}",
            )

        latest_revision = str(meta_payload.get("feed_revision") or "").strip() or None
        latest_published_at = str(meta_payload.get("published_at") or "").strip() or None
        meta_channel = str(meta_payload.get("channel") or "").strip() or channel
        if meta_channel != channel:
            return FeedRevisionVerifyResult(
                revision=revision,
                channel=channel,  # type: ignore[arg-type]
                verified=False,
                latestRevision=latest_revision,
                latestPublishedAt=latest_published_at,
                reason=f"publisher channel mismatch ({meta_channel})",
            )
        bundle_revision = str(bundle_payload.get("feed_revision") or "").strip()
        if latest_revision != revision or bundle_revision != revision:
            return FeedRevisionVerifyResult(
                revision=revision,
                channel=channel,  # type: ignore[arg-type]
                verified=False,
                latestRevision=latest_revision,
                latestPublishedAt=latest_published_at,
                reason=(
                    f"latest pointer mismatch (meta={latest_revision or 'none'}, "
                    f"bundle={bundle_revision or 'none'})"
                ),
            )

        digest = _canonical_json_sha(bundle_payload)
        sha_from_meta = str(meta_payload.get("sha256") or "").strip() or None
        if sha_from_meta and sha_from_meta != digest:
            return FeedRevisionVerifyResult(
                revision=revision,
                channel=channel,  # type: ignore[arg-type]
                verified=False,
                latestRevision=latest_revision,
                latestPublishedAt=latest_published_at,
                sha256=digest,
                reason="latest.meta checksum mismatch",
            )
        return FeedRevisionVerifyResult(
            revision=revision,
            channel=channel,  # type: ignore[arg-type]
            verified=True,
            latestRevision=latest_revision,
            latestPublishedAt=latest_published_at,
            sha256=digest,
            reason=None,
        )

    def verify_revision_publisher(self, revision: str) -> FeedRevisionVerifyResult:
        with self.db.session() as session:
            row = session.get(CPFeedRevision, revision)
            if row is None:
                raise LookupError("revision not found")
            return self._verify_published_revision(
                channel=str(row.channel).strip().lower(),
                revision=row.revision,
                published=str(row.status).strip().lower() == "published",
            )

    def _release_rollout_summary(
        self, session, *, revision: str, environment: Literal["dev", "prod"], include_frozen: bool
    ) -> FeedReleaseRolloutSummary:
        rows = session.scalars(select(CPInstance)).all()
        target_rows: list[CPInstance] = []
        for row in rows:
            if self._normalize_environment(row.environment) != environment:
                continue
            if row.frozen and not include_frozen:
                continue
            target_rows.append(row)

        failure_counts: dict[str, int] = {}
        on_revision = 0
        failed = 0
        pending = 0
        frozen = 0
        for row in target_rows:
            if row.frozen:
                frozen += 1
            if str(row.last_revision).strip() == revision:
                on_revision += 1
            sync_status = _normalize_sync_status(str(row.sync_status))
            if sync_status == "failed":
                failed += 1
                reason = str((row.feed_status_json or {}).get("lastError") or "").strip()
                bucket = reason.split(";", 1)[0].strip() if reason else "unknown"
                failure_counts[bucket] = failure_counts.get(bucket, 0) + 1
            elif sync_status == "pending":
                pending += 1
        total = len(target_rows)
        out_of_date = max(0, total - on_revision)
        failure_buckets = [
            {"reason": reason, "count": count}
            for reason, count in sorted(
                failure_counts.items(), key=lambda item: item[1], reverse=True
            )
        ][:5]
        return FeedReleaseRolloutSummary(
            environment=environment,
            total=total,
            onRevision=on_revision,
            outOfDate=out_of_date,
            failed=failed,
            pending=pending,
            frozen=frozen,
            sampledAt=_now(),
            failureBuckets=failure_buckets,
        )

    def feed_release_status(
        self,
        revision: str,
        *,
        environment: Literal["dev", "prod"] = "prod",
        include_frozen: bool = False,
    ) -> FeedReleaseStatus:
        with self.db.session() as session:
            row = session.get(CPFeedRevision, revision)
            if row is None:
                raise LookupError("revision not found")
            issues, blocked_unvalidated_count = self._publish_guardrail_issues(session, row)
            preflight_blocked = any(item.severity == "error" for item in issues)
            verify = self._verify_published_revision(
                channel=str(row.channel).strip().lower(),
                revision=row.revision,
                published=str(row.status).strip().lower() == "published",
            )
            rollout = self._release_rollout_summary(
                session,
                revision=row.revision,
                environment=environment,
                include_frozen=include_frozen,
            )

        stages: list[FeedReleaseStage] = [
            FeedReleaseStage(
                key="preflight",
                label="Preflight",
                status="failed" if preflight_blocked else "passed",
                message=(
                    f"Blocked by {len(issues)} guardrail issue(s)."
                    if preflight_blocked
                    else "Guardrails passed."
                ),
            ),
            FeedReleaseStage(
                key="publish",
                label="Publish",
                status=(
                    "passed"
                    if str(row.status).strip().lower() == "published"
                    else ("failed" if preflight_blocked else "pending")
                ),
                message=(
                    f"Revision status is {row.status}."
                    if str(row.status).strip().lower() == "published"
                    else "Revision has not been published."
                ),
            ),
            FeedReleaseStage(
                key="pointer_verify",
                label="Pointer Verify",
                status="passed" if verify.verified else "failed",
                message=verify.reason,
            ),
            FeedReleaseStage(
                key="rollout",
                label="Rollout Snapshot",
                status="warning" if rollout.failed > 0 or rollout.outOfDate > 0 else "passed",
                message=(
                    f"{rollout.onRevision}/{rollout.total} instances on target revision; "
                    f"{rollout.failed} failed sync."
                ),
            ),
        ]
        status: Literal["not_released", "failed", "released"]
        message: str | None = None
        if str(row.status).strip().lower() != "published":
            status = "not_released"
            message = "Revision is not published."
        elif verify.verified:
            status = "released"
            message = "Published and pointer verified."
        else:
            status = "failed"
            message = verify.reason or "Pointer verification failed."
        if blocked_unvalidated_count > 0:
            message = (
                f"{message or ''} Unvalidated blockers: {blocked_unvalidated_count}."
            ).strip()
        return FeedReleaseStatus(
            revision=row.revision,
            channel=row.channel,  # type: ignore[arg-type]
            status=status,
            message=message,
            stages=stages,
            verify=verify,
            rollout=rollout,
        )

    def release_revision(
        self,
        revision: str,
        *,
        actor: str = "publisher@local",
        force: bool = False,
        reason: str | None = None,
        environment: Literal["dev", "prod"] = "prod",
        include_frozen: bool = False,
    ) -> FeedReleaseStatus:
        with self.db.session() as session:
            row = session.get(CPFeedRevision, revision)
            if row is None:
                raise LookupError("revision not found")
            already_published = str(row.status).strip().lower() == "published"
        if not already_published:
            try:
                self.publish_revision(revision, actor=actor, force=force, reason=reason)
            except ValueError as exc:
                status = self.feed_release_status(
                    revision, environment=environment, include_frozen=include_frozen
                )
                status.status = "failed"
                status.message = str(exc)
                for stage in status.stages:
                    if stage.key == "publish":
                        stage.status = "failed"
                        stage.message = str(exc)
                return status
        status = self.feed_release_status(
            revision, environment=environment, include_frozen=include_frozen
        )
        if status.status == "released":
            with self.lock:
                with self.db.session() as session:
                    session.add(
                        CPAuditEvent(
                            id=str(uuid4()),
                            actor=actor,
                            action="feed.release.completed",
                            instance_id=None,
                            instance_name=None,
                            timestamp=_now(),
                            metadata_json={
                                "channel": status.channel,
                                "revision": status.revision,
                                "environment": environment,
                            },
                        )
                    )
        return status

    def audit(
        self,
        search: str | None,
        action: str | None,
        instance: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[AuditEntry], int]:
        with self.db.session() as session:
            rows = session.scalars(
                select(CPAuditEvent).order_by(CPAuditEvent.timestamp.desc())
            ).all()

        items = [
            AuditEntry(
                id=row.id,
                actor=row.actor,
                action=row.action,
                instanceId=row.instance_id,
                instanceName=row.instance_name,
                timestamp=row.timestamp,
                metadata=row.metadata_json,
            )
            for row in rows
        ]
        if search:
            q = search.lower()
            items = [
                item
                for item in items
                if q in item.actor.lower()
                or q in item.action.lower()
                or q in (item.instanceName or "").lower()
            ]
        if action:
            items = [item for item in items if item.action == action]
        if instance:
            items = [item for item in items if item.instanceId == instance]
        return _paginate(items, page, page_size)

    def invite_user(self, name: str, email: str, role: str) -> None:
        with self.lock:
            user_id = f"user-{uuid4().hex[:8]}"
            normalized_email = (email or "").strip().lower()
            with self.db.session() as session:
                session.add(
                    CPUser(
                        id=user_id,
                        name=name,
                        email=normalized_email,
                        role=role,
                        last_active=_now(),
                    )
                )
                if normalized_email:
                    existing_membership = session.scalars(
                        select(CPOrgMembership).where(
                            CPOrgMembership.org_id == "org-provider",
                            CPOrgMembership.user_email == normalized_email,
                            CPOrgMembership.status == "active",
                        )
                    ).first()
                    if existing_membership is None:
                        session.add(
                            CPOrgMembership(
                                id=f"orgm-{uuid4().hex[:8]}",
                                org_id="org-provider",
                                user_email=normalized_email,
                                role=self._membership_role_for_user_role(role),
                                status="active",
                                created_at=_now(),
                            )
                        )
                    else:
                        existing_membership.role = self._membership_role_for_user_role(role)

    def update_user_role(self, user_id: str, role: str) -> None:
        with self.lock:
            with self.db.session() as session:
                user = session.get(CPUser, user_id)
                if user is None:
                    return
                user.role = role
                user.last_active = _now()
                email = (user.email or "").strip().lower()
                membership = session.scalars(
                    select(CPOrgMembership).where(
                        CPOrgMembership.org_id == "org-provider",
                        CPOrgMembership.user_email == email,
                        CPOrgMembership.status == "active",
                    )
                ).first()
                if membership is not None:
                    membership.role = self._membership_role_for_user_role(role)

    def list_nodes(self) -> list[NodeSummary]:
        with self.db.session() as session:
            self._refresh_stale_node_statuses(session)
            rows = session.scalars(select(CPNode).order_by(CPNode.name.asc())).all()
            latest_by_node = {
                row.id: self._latest_capacity_snapshot(session, row.id) for row in rows
            }
        return [self._node_summary(row, latest_capacity=latest_by_node.get(row.id)) for row in rows]

    def get_node(self, node_id: str) -> NodeDetail:
        with self.db.session() as session:
            self._refresh_stale_node_statuses(session)
            row = session.get(CPNode, node_id)
            if row is None:
                fallback = session.scalars(select(CPNode).order_by(CPNode.name.asc())).first()
                if fallback is None:
                    raise LookupError("node not found")
                return self._node_detail(session, fallback)
            return self._node_detail(session, row)

    def register_node(
        self,
        name: str,
        address: str,
        region: str,
        max_instances: int,
        labels: dict[str, str],
        status: str = "active",
        reason: str = "registered by operator",
        metadata_json: dict[str, str] | None = None,
    ) -> NodeDetail:
        with self.lock:
            with self.db.session() as session:
                existing = session.scalars(
                    select(CPNode).where((CPNode.name == name) | (CPNode.address == address))
                ).first()
                if existing is not None:
                    raise ValueError("node with the same name or address already exists")
                node = CPNode(
                    id=f"node-{uuid4().hex[:8]}",
                    name=name,
                    address=address,
                    region=region,
                    status=status,
                    max_instances=max_instances,
                    current_instances=0,
                    last_heartbeat=_now(),
                    labels_json=labels,
                )
                session.add(node)
                session.add(
                    CPNodeEvent(
                        id=str(uuid4()),
                        node_id=node.id,
                        action="register",
                        reason=reason,
                        timestamp=_now(),
                        metadata_json=metadata_json or {"address": address},
                    )
                )
                return self._node_detail(session, node)

    def create_node_onboarding_token(
        self,
        region: str,
        max_instances: int,
        labels: dict[str, str],
        ttl_seconds: int = 900,
    ) -> tuple[str, str]:
        token = f"cpnt_{token_urlsafe(32)}"
        token_hash = _hash_onboarding_token(token)
        expires_at = (
            (datetime.now(tz=UTC) + timedelta(seconds=max(60, min(86400, ttl_seconds))))
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        with self.lock:
            with self.db.session() as session:
                session.add(
                    CPNodeOnboardingToken(
                        id=f"cpnot-{uuid4().hex[:10]}",
                        token_hash=token_hash,
                        created_at=_now(),
                        expires_at=expires_at,
                        used_at=None,
                        metadata_json={
                            "region": region,
                            "max_instances": str(max_instances),
                            "labels": ",".join(f"{k}={v}" for k, v in sorted(labels.items())),
                        },
                    )
                )
        return token, expires_at

    def _node_onboarding_token_summary(
        self, row: CPNodeOnboardingToken
    ) -> NodeOnboardingTokenSummary:
        metadata = dict(row.metadata_json or {})
        now = datetime.now(tz=UTC)
        used_at = row.used_at
        is_expired = _parse_timestamp(row.expires_at) < now
        is_revoked = (metadata.get("revoked") or "").strip().lower() == "true"
        if is_revoked:
            status = "revoked"
        elif used_at:
            status = "used"
        elif is_expired:
            status = "expired"
        else:
            status = "active"
        try:
            max_instances = max(1, int(metadata.get("max_instances", "1")))
        except (TypeError, ValueError):
            max_instances = 1
        return NodeOnboardingTokenSummary(
            id=row.id,
            createdAt=row.created_at,
            expiresAt=row.expires_at,
            usedAt=used_at,
            status=status,
            region=(metadata.get("region") or "").strip() or "unknown",
            maxInstances=max_instances,
            labels=_parse_compact_labels((metadata.get("labels") or "").strip()),
        )

    def list_node_onboarding_tokens(self) -> list[NodeOnboardingTokenSummary]:
        with self.db.session() as session:
            rows = session.scalars(
                select(CPNodeOnboardingToken).order_by(CPNodeOnboardingToken.created_at.desc())
            ).all()
        return [self._node_onboarding_token_summary(row) for row in rows]

    def revoke_node_onboarding_token(self, token_id: str) -> NodeOnboardingTokenSummary:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPNodeOnboardingToken, token_id)
                if row is None:
                    raise LookupError("onboarding token not found")
                metadata = dict(row.metadata_json or {})
                if row.used_at is not None and (metadata.get("revoked") or "").lower() != "true":
                    raise ValueError("onboarding token already used")
                metadata["revoked"] = "true"
                metadata["revoked_at"] = _now()
                row.metadata_json = metadata
                if row.used_at is None:
                    row.used_at = _now()
                return self._node_onboarding_token_summary(row)

    def register_node_with_onboarding_token(
        self, token: str, name: str, address: str, labels: dict[str, str]
    ) -> NodeDetail:
        token_hash = _hash_onboarding_token(token)
        with self.lock:
            with self.db.session() as session:
                row = session.scalars(
                    select(CPNodeOnboardingToken).where(
                        CPNodeOnboardingToken.token_hash == token_hash
                    )
                ).first()
                if row is None:
                    raise ValueError("invalid onboarding token")
                metadata = dict(row.metadata_json or {})
                if (metadata.get("revoked") or "").strip().lower() == "true":
                    raise ValueError("onboarding token revoked")
                if row.used_at is not None:
                    raise ValueError("onboarding token already used")
                if _parse_timestamp(row.expires_at) < datetime.now(tz=UTC):
                    raise ValueError("onboarding token expired")
                row.used_at = _now()

        region = (metadata.get("region") or "").strip()
        if not region:
            raise ValueError("onboarding token missing region")
        try:
            max_instances = max(1, int(metadata.get("max_instances", "50")))
        except ValueError as exc:
            raise ValueError("onboarding token missing max_instances") from exc

        token_labels = _parse_compact_labels((metadata.get("labels") or "").strip())
        merged_labels = dict(token_labels)
        merged_labels.update(labels or {})
        merged_labels.setdefault("onboarded", "true")

        return self.register_node(
            name=name,
            address=address,
            region=region,
            max_instances=max_instances,
            labels=merged_labels,
            status="draining",
            reason="registered via onboarding token",
            metadata_json={"address": address, "mode": "onboarding"},
        )

    def _set_node_status(self, node_id: str, status: str, reason: str) -> None:
        with self.lock:
            with self.db.session() as session:
                self._refresh_stale_node_statuses(session)
                node = session.get(CPNode, node_id)
                if node is None:
                    return
                node.status = status
                node.last_heartbeat = _now()
                session.add(
                    CPNodeEvent(
                        id=str(uuid4()),
                        node_id=node.id,
                        action=status,
                        reason=reason,
                        timestamp=_now(),
                        metadata_json=None,
                    )
                )

    def drain_node(self, node_id: str, reason: str) -> None:
        self._set_node_status(node_id, "draining", reason)

    def activate_node(self, node_id: str, reason: str) -> None:
        self._set_node_status(node_id, "active", reason)

    def decommission_node(self, node_id: str, reason: str) -> None:
        self._set_node_status(node_id, "decommissioned", reason)

    def heartbeat_node(
        self,
        node_id: str,
        cpu_allocatable_millicores: int | None,
        cpu_used_millicores: int | None,
        memory_allocatable_mb: int | None,
        memory_used_mb: int | None,
        disk_allocatable_gb: int | None,
        disk_used_gb: int | None,
        instance_count: int | None,
    ) -> NodeDetail | None:
        with self.lock:
            with self.db.session() as session:
                self._refresh_stale_node_statuses(session)
                node = session.get(CPNode, node_id)
                if node is None:
                    return None
                node.last_heartbeat = _now()
                if node.status in {"offline", "decommissioned"}:
                    node.status = "active"
                    session.add(
                        CPNodeEvent(
                            id=str(uuid4()),
                            node_id=node.id,
                            action="active",
                            reason="heartbeat recovered",
                            timestamp=_now(),
                            metadata_json=None,
                        )
                    )

                if instance_count is not None:
                    node.current_instances = min(node.max_instances, max(0, instance_count))

                has_capacity = all(
                    value is not None
                    for value in (
                        cpu_allocatable_millicores,
                        cpu_used_millicores,
                        memory_allocatable_mb,
                        memory_used_mb,
                        disk_allocatable_gb,
                        disk_used_gb,
                        instance_count,
                    )
                )
                if has_capacity:
                    session.add(
                        CPNodeCapacitySnapshot(
                            id=str(uuid4()),
                            node_id=node.id,
                            timestamp=_now(),
                            cpu_allocatable_millicores=int(cpu_allocatable_millicores or 0),
                            cpu_used_millicores=int(cpu_used_millicores or 0),
                            memory_allocatable_mb=int(memory_allocatable_mb or 0),
                            memory_used_mb=int(memory_used_mb or 0),
                            disk_allocatable_gb=int(disk_allocatable_gb or 0),
                            disk_used_gb=int(disk_used_gb or 0),
                            instance_count=int(instance_count or 0),
                        )
                    )

                session.add(
                    CPNodeEvent(
                        id=str(uuid4()),
                        node_id=node.id,
                        action="heartbeat",
                        reason="node heartbeat",
                        timestamp=_now(),
                        metadata_json={
                            "capacity_snapshot": "yes" if has_capacity else "no",
                            "instance_count": str(node.current_instances),
                        },
                    )
                )
                return self._node_detail(session, node)

    def get_instance_placement(self, instance_id: str) -> InstancePlacement | None:
        with self.db.session() as session:
            row = session.get(CPInstancePlacement, instance_id)
            if row is None:
                return None
            return InstancePlacement(
                instanceId=row.instance_id,
                nodeId=row.node_id,
                assignedAt=row.assigned_at,
                status=row.status,  # type: ignore[arg-type]
            )

    def get_instance_provisioning_job(self, instance_id: str) -> ProvisioningJob | None:
        with self.db.session() as session:
            instance = session.get(CPInstance, instance_id)
            if instance is None:
                return None
            row = session.scalars(
                select(CPProvisioningJob)
                .where(
                    or_(
                        CPProvisioningJob.instance_id == instance_id,
                        CPProvisioningJob.slug == instance.slug,
                    )
                )
                .order_by(CPProvisioningJob.created_at.desc())
            ).first()
            if row is None:
                return None
            return self._provisioning_job(row)

    def _pick_node(self, session, region: str, preferred_node_id: str | None) -> CPNode | None:
        self._refresh_stale_node_statuses(session)
        if preferred_node_id:
            preferred = session.get(CPNode, preferred_node_id)
            if (
                preferred
                and preferred.status == "active"
                and self._has_schedulable_capacity(preferred)
            ):
                return preferred

        policy = (
            self.placement_policy if self.placement_policy in {"binpack", "spread"} else "binpack"
        )
        sort_key = (
            (lambda row: (-row.current_instances, row.name))
            if policy == "binpack"
            else (lambda row: (row.current_instances, row.name))
        )

        regional_nodes = session.scalars(
            select(CPNode).where(CPNode.status == "active").where(CPNode.region == region)
        ).all()
        regional_candidates = [row for row in regional_nodes if self._has_schedulable_capacity(row)]
        if regional_candidates:
            regional_candidates.sort(key=sort_key)
            return regional_candidates[0]

        any_nodes = session.scalars(select(CPNode).where(CPNode.status == "active")).all()
        any_candidates = [row for row in any_nodes if self._has_schedulable_capacity(row)]
        if any_candidates:
            any_candidates.sort(key=sort_key)
            return any_candidates[0]
        return None

    def _build_preflight_result(
        self, session, region: str, preferred_node_id: str | None = None
    ) -> ProvisionPreflightResult:
        self._refresh_stale_node_statuses(session)
        rows = session.scalars(select(CPNode).order_by(CPNode.name.asc())).all()
        selected = self._pick_node(
            session=session, region=region, preferred_node_id=preferred_node_id
        )

        reasons: list[str] = []
        active_nodes = [row for row in rows if row.status == "active"]
        if not active_nodes:
            reasons.append("no active nodes available")
        regional_active_nodes = [row for row in active_nodes if row.region == region]
        if not regional_active_nodes:
            reasons.append(f"no active nodes in region {region}")
        active_candidates = [row for row in active_nodes if self._has_schedulable_capacity(row)]
        if not active_candidates:
            reasons.append(
                "no active nodes with schedulable capacity "
                f"(headroom={self.placement_headroom_slots})"
            )
        if preferred_node_id:
            preferred = session.get(CPNode, preferred_node_id)
            if preferred is None:
                reasons.append(f"preferred node {preferred_node_id} was not found")
            elif preferred.status != "active":
                reasons.append(
                    f"preferred node {preferred_node_id} is {preferred.status} (not active)"
                )
            elif not self._has_schedulable_capacity(preferred):
                reasons.append(
                    f"preferred node {preferred_node_id} is at capacity "
                    f"({preferred.current_instances}/{preferred.max_instances})"
                )

        nodes: list[ProvisionPreflightNode] = []
        for row in rows:
            row_reasons: list[str] = []
            if row.status != "active":
                row_reasons.append(f"status={row.status}")
            if row.region != region:
                row_reasons.append(f"region={row.region}")
            if not self._has_schedulable_capacity(row):
                row_reasons.append(f"capacity={row.current_instances}/{row.max_instances}")
            nodes.append(
                ProvisionPreflightNode(
                    id=row.id,
                    name=row.name,
                    region=row.region,
                    status=row.status,  # type: ignore[arg-type]
                    currentInstances=row.current_instances,
                    maxInstances=row.max_instances,
                    schedulable=len(row_reasons) == 0,
                    reason=", ".join(row_reasons) if row_reasons else None,
                )
            )

        return ProvisionPreflightResult(
            region=region,
            preferredNodeId=preferred_node_id,
            selectedNodeId=selected.id if selected is not None else None,
            schedulable=selected is not None,
            reasons=reasons,
            nodes=nodes,
        )

    def provision_preflight(
        self, region: str, preferred_node_id: str | None = None
    ) -> ProvisionPreflightResult:
        with self.db.session() as session:
            if self.bootstrap_node_auto_register:
                self._ensure_bootstrap_node(session, region_hint=region)
            return self._build_preflight_result(
                session=session, region=region, preferred_node_id=preferred_node_id
            )

    def move_instance(
        self,
        instance_id: str,
        target_node_id: str,
        reason: str,
        actor: str = "operator@local",
    ) -> InstancePlacement | None:
        with self.lock:
            with self.db.session() as session:
                self._refresh_stale_node_statuses(session)
                instance = session.get(CPInstance, instance_id)
                target = session.get(CPNode, target_node_id)
                placement = session.get(CPInstancePlacement, instance_id)
                if instance is None or target is None:
                    return None
                if target.status != "active":
                    raise ValueError("target node is not active")
                if not self._has_schedulable_capacity(target) and (
                    placement is None or placement.node_id != target.id
                ):
                    raise ValueError("target node has no schedulable capacity")

                previous_node_id = placement.node_id if placement is not None else None
                if placement is None:
                    placement = CPInstancePlacement(
                        instance_id=instance_id,
                        node_id=target.id,
                        assigned_at=_now(),
                        status="assigned",
                    )
                    session.add(placement)
                else:
                    placement.node_id = target.id
                    placement.status = "assigned"
                    placement.assigned_at = _now()

                if previous_node_id and previous_node_id != target.id:
                    previous = session.get(CPNode, previous_node_id)
                    if previous is not None and previous.current_instances > 0:
                        previous.current_instances -= 1
                        move_hook = os.getenv("CONTROL_MOVE_HOOK", "none").strip().lower()
                        if move_hook == "drain-source" and previous.status == "active":
                            previous.status = "draining"
                            session.add(
                                CPNodeEvent(
                                    id=str(uuid4()),
                                    node_id=previous.id,
                                    action="draining",
                                    reason=f"move hook drain-source for instance {instance_id}",
                                    timestamp=_now(),
                                    metadata_json={"instance_id": instance_id},
                                )
                            )
                if previous_node_id != target.id:
                    target.current_instances += 1

                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="instance.move",
                        instance_id=instance_id,
                        instance_name=instance.customer,
                        timestamp=_now(),
                        metadata_json={
                            "from_node_id": previous_node_id or "",
                            "to_node_id": target.id,
                            "reason": reason,
                        },
                    )
                )

                return InstancePlacement(
                    instanceId=placement.instance_id,
                    nodeId=placement.node_id,
                    assignedAt=placement.assigned_at,
                    status=placement.status,  # type: ignore[arg-type]
                )

    def provision_instance(
        self,
        slug: str,
        customer: str,
        environment: str,
        region: str,
        channel: str,
        actor: str = "operator@local",
        profile: str = "standard",
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
        approval_ref: str | None = None,
        idempotency_key: str | None = None,
        preferred_node_id: str | None = None,
        base_domain: str = "baseliner.online",
        dry_run: bool = False,
    ) -> ProvisioningJob:
        environment = self._normalize_environment(environment)
        with self.lock:
            job_id = f"job-{uuid4().hex[:10]}"
            created_at = _now()
            tenant_url = f"https://{slug}.{base_domain}"
            request_data: dict[str, str | bool | None] = {
                "slug": slug,
                "customer": customer,
                "environment": environment,
                "region": region,
                "channel": channel,
                "profile": profile,
                "actor": actor,
                "api_image_override": (api_image_override or "").strip() or None,
                "ui_image_override": (ui_image_override or "").strip() or None,
                "approval_ref": (approval_ref or "").strip() or None,
                "idempotency_key": (idempotency_key or "").strip() or None,
                "preferred_node_id": preferred_node_id,
                "base_domain": base_domain,
                "tenant_url": tenant_url,
                "dry_run": dry_run,
                "readiness_policy": str(
                    getattr(self.provisioning, "readiness_policy", "prod_strict")
                ),
                "readiness_envs": ",".join(
                    tuple(getattr(self.provisioning, "readiness_envs", ("prod",)))
                ),
            }
            with self.db.session() as session:
                normalized_idempotency = (idempotency_key or "").strip() or None
                if normalized_idempotency:
                    existing = session.scalars(
                        select(CPProvisioningJob)
                        .where(CPProvisioningJob.idempotency_key == normalized_idempotency)
                        .order_by(CPProvisioningJob.created_at.desc())
                    ).first()
                    if existing is not None:
                        if existing.slug != slug:
                            raise ValueError("idempotencyKey already used for a different slug")
                        return self._provisioning_job(existing)
                if self.bootstrap_node_auto_register:
                    self._ensure_bootstrap_node(session, region_hint=region)
                preflight = self._build_preflight_result(
                    session=session, region=region, preferred_node_id=preferred_node_id
                )
                if not preflight.schedulable:
                    detail = (
                        "; ".join(preflight.reasons)
                        if preflight.reasons
                        else "no schedulable nodes"
                    )
                    raise ValueError(f"preflight failed: {detail}")
                job = CPProvisioningJob(
                    id=job_id,
                    slug=slug,
                    status="pending",
                    created_at=created_at,
                    started_at=None,
                    finished_at=None,
                    node_id=None,
                    instance_id=None,
                    tenant_url=tenant_url,
                    dry_run=dry_run,
                    idempotency_key=normalized_idempotency,
                    cancel_requested=False,
                    request_json=request_data,
                    logs_json=[],
                    error=None,
                )
                session.add(job)
                pending_step = {
                    "name": "queued",
                    "status": "ok",
                    "message": "provisioning job queued",
                    "timestamp": _now(),
                }
                job.logs_json = self._format_steps([pending_step])
                self._persist_job_steps(session, job.id, [pending_step])
                created = self._provisioning_job(job)

        # Dry-run remains synchronous for immediate operator feedback.
        if dry_run or not self.provision_async_enabled:
            return self._execute_provisioning_job(job_id)
        self._enqueue_job(job_id)
        return created

    def _execute_provisioning_job(self, job_id: str) -> ProvisioningJob:
        with self.lock:
            with self.db.session() as session:
                job = session.get(CPProvisioningJob, job_id)
                if job is None:
                    raise LookupError("provisioning job disappeared")
                if job.status not in {"pending", "running"}:
                    return self._provisioning_job(job)
                if job.cancel_requested:
                    cancel_step = {
                        "name": "cancel",
                        "status": "ok",
                        "message": "canceled by operator before execution",
                        "timestamp": _now(),
                    }
                    job.status = "failed"
                    job.finished_at = _now()
                    job.error = "canceled by operator"
                    job.logs_json = [*job.logs_json, *self._format_steps([cancel_step])]
                    self._persist_job_steps(session, job.id, [cancel_step])
                    return self._provisioning_job(job)

                payload = dict(job.request_json or {})
                slug = str(payload.get("slug", job.slug))
                customer = str(payload.get("customer", "Unknown Customer"))
                actor = str(payload.get("actor", "operator@local"))
                environment = self._normalize_environment(str(payload.get("environment", "prod")))
                region = str(payload.get("region", "us-east"))
                channel = str(payload.get("channel", "stable"))
                profile = str(payload.get("profile", "standard"))
                dry_run = bool(payload.get("dry_run", False))
                preferred_node_id = (
                    str(payload["preferred_node_id"]) if payload.get("preferred_node_id") else None
                )
                tenant_url = str(
                    payload.get("tenant_url", job.tenant_url or f"https://{slug}.baseliner.online")
                )
                api_image_override = (
                    str(payload["api_image_override"])
                    if payload.get("api_image_override")
                    else None
                )
                ui_image_override = (
                    str(payload["ui_image_override"]) if payload.get("ui_image_override") else None
                )

                self._refresh_stale_node_statuses(session)
                if self.bootstrap_node_auto_register:
                    self._ensure_bootstrap_node(session, region_hint=region)
                existing = session.scalars(
                    select(CPInstance).where(CPInstance.slug == slug)
                ).first()
                if existing is not None:
                    fail_steps = [
                        {
                            "name": "validate",
                            "status": "error",
                            "message": f"instance slug '{slug}' already exists",
                            "timestamp": _now(),
                        }
                    ]
                    job.status = "failed"
                    job.finished_at = _now()
                    job.error = f"instance slug '{slug}' already exists"
                    job.logs_json = [*job.logs_json, *self._format_steps(fail_steps)]
                    self._persist_job_steps(session, job.id, fail_steps)
                    return self._provisioning_job(job)

                node = self._pick_node(
                    session=session, region=region, preferred_node_id=preferred_node_id
                )
                if node is None:
                    fail_steps = [
                        {
                            "name": "schedule",
                            "status": "error",
                            "message": "no active nodes with available capacity",
                            "timestamp": _now(),
                        }
                    ]
                    job.status = "failed"
                    job.finished_at = _now()
                    job.error = "no active nodes with available capacity"
                    job.logs_json = [*job.logs_json, *self._format_steps(fail_steps)]
                    self._persist_job_steps(session, job.id, fail_steps)
                    return self._provisioning_job(job)

                schedule_steps = [
                    {
                        "name": "schedule",
                        "status": "ok",
                        "message": f"selected node {node.id}",
                        "timestamp": _now(),
                    },
                    {
                        "name": "schedule",
                        "status": "ok",
                        "message": f"tenant_url={tenant_url}",
                        "timestamp": _now(),
                    },
                ]
                job.status = "running"
                job.started_at = job.started_at or _now()
                job.node_id = node.id
                job.tenant_url = tenant_url
                job.logs_json = [*job.logs_json, *self._format_steps(schedule_steps)]
                self._persist_job_steps(session, job.id, schedule_steps)

                rollout_api_image_override, rollout_ui_image_override = (
                    self._effective_images_for_channel(session, channel)
                )
                effective_api_override = (
                    api_image_override or ""
                ).strip() or rollout_api_image_override
                effective_ui_override = (
                    ui_image_override or ""
                ).strip() or rollout_ui_image_override

        attempt = 1
        last_error = ""
        provision_result = None

        def _cancel_requested() -> bool:
            with self.db.session() as session:
                job = session.get(CPProvisioningJob, job_id)
                return bool(job and job.cancel_requested)

        while attempt <= self.provision_retry_max_attempts:
            if _cancel_requested():
                with self.db.session() as session:
                    job = session.get(CPProvisioningJob, job_id)
                    if job is None:
                        raise LookupError("provisioning job disappeared")
                    step = {
                        "name": "cancel",
                        "status": "ok",
                        "message": "canceled by operator",
                        "timestamp": _now(),
                    }
                    job.status = "failed"
                    job.finished_at = _now()
                    job.error = "canceled by operator"
                    job.logs_json = [*job.logs_json, *self._format_steps([step])]
                    self._persist_job_steps(session, job.id, [step])
                    return self._provisioning_job(job)
            try:
                provision_result = self.provisioning.provision(
                    slug=slug,
                    base_url=tenant_url,
                    dry_run=dry_run,
                    channel=channel,
                    environment=environment,
                    profile=profile,
                    api_image_override=effective_api_override,
                    ui_image_override=effective_ui_override,
                )
                if provision_result.ok:
                    break
                last_error = provision_result.error or "unknown provisioning error"
            except Exception as exc:
                provision_result = None
                last_error = str(exc)

            is_transient = self._is_transient_provision_error(last_error)
            if not is_transient or attempt >= self.provision_retry_max_attempts:
                break
            backoff_seconds = self.provision_retry_backoff_seconds * attempt
            retry_step = {
                "name": "retry",
                "status": "running",
                "message": (
                    f"attempt {attempt} failed with transient error; retrying in {backoff_seconds}s: "
                    f"{last_error}"
                ),
                "timestamp": _now(),
            }
            with self.db.session() as session:
                job = session.get(CPProvisioningJob, job_id)
                if job is not None and job.status in {"pending", "running"}:
                    job.logs_json = [*job.logs_json, *self._format_steps([retry_step])]
                    self._persist_job_steps(session, job.id, [retry_step])
            elapsed = 0
            while elapsed < backoff_seconds:
                if _cancel_requested():
                    break
                sleep(1)
                elapsed += 1
            attempt += 1

        if provision_result is None:
            with self.db.session() as session:
                job = session.get(CPProvisioningJob, job_id)
                if job is None:
                    raise LookupError("provisioning job disappeared")
                step = {
                    "name": "provision",
                    "status": "error",
                    "message": last_error or "unknown provisioning error",
                    "timestamp": _now(),
                }
                job.status = "failed"
                job.finished_at = _now()
                job.error = last_error or "unknown provisioning error"
                job.logs_json = [*job.logs_json, *self._format_steps([step])]
                self._persist_job_steps(session, job.id, [step])
                return self._provisioning_job(job)

        output_lines = [line for line in provision_result.output.splitlines() if line.strip()]
        cmd_line = " ".join(provision_result.command)
        logs = [f"executor: {cmd_line}", *self._format_steps(provision_result.steps), *output_lines]

        with self.db.session() as session:
            job = session.get(CPProvisioningJob, job_id)
            if job is None:
                raise LookupError("provisioning job disappeared")
            if job.cancel_requested:
                canceled_step = {
                    "name": "cancel",
                    "status": "ok",
                    "message": "canceled by operator",
                    "timestamp": _now(),
                }
                cleanup_logs: list[str] = []
                if provision_result.ok and not dry_run:
                    destroy_result = self.provisioning.destroy(
                        slug=slug,
                        base_url=tenant_url,
                        keep_data=False,
                        keep_database=False,
                        keep_dns=False,
                    )
                    cleanup_output = [
                        line for line in destroy_result.output.splitlines() if line.strip()
                    ]
                    cleanup_logs = [
                        f"cleanup_executor: {' '.join(destroy_result.command)}",
                        *self._format_steps(destroy_result.steps),
                        *cleanup_output,
                    ]
                job.status = "failed"
                job.finished_at = _now()
                job.logs_json = [
                    *job.logs_json,
                    *logs,
                    *cleanup_logs,
                    *self._format_steps([canceled_step]),
                ]
                job.error = "canceled by operator"
                self._persist_job_steps(session, job.id, [canceled_step])
                return self._provisioning_job(job)

            if provision_result.ok:
                instance_id = f"inst-{uuid4().hex[:8]}"
                result_database = getattr(provision_result, "database", None)
                session.add(
                    CPInstance(
                        id=instance_id,
                        slug=slug,
                        customer=customer,
                        environment=environment,
                        region=region,
                        health="healthy",
                        last_heartbeat=_now(),
                        channel=channel,
                        last_revision="",
                        sync_status="pending",
                        frozen=False,
                        tenant_url=tenant_url,
                        metrics_json={
                            "devices": 0,
                            "policies": 0,
                            "runs24h": 0,
                            "failures24h": 0,
                        },
                        recent_events_json=[
                            {
                                "id": str(uuid4()),
                                "message": "Provisioned instance",
                                "timestamp": _now(),
                                "type": "heartbeat",
                            }
                        ],
                        feed_status_json={
                            "lastCheckedAt": _now(),
                            "lastAppliedRevision": "",
                            "lastError": None,
                        },
                        labels_json={},
                    )
                )
                if result_database:
                    session.add(
                        CPInstanceDatabase(
                            instance_id=instance_id,
                            database_name=str(result_database.get("database_name", "")),
                            database_user=str(result_database.get("database_user", "")),
                            database_host=str(result_database.get("database_host", "")),
                            database_port=(
                                int(result_database["database_port"])
                                if result_database.get("database_port") is not None
                                else None
                            ),
                            status="unknown",
                            last_checked_at=None,
                            last_error=None,
                            size_bytes=None,
                            num_backends=None,
                            xact_commit=None,
                            xact_rollback=None,
                            blks_read=None,
                            blks_hit=None,
                            deadlocks=None,
                            stats_reset=None,
                        )
                    )
                session.add(
                    CPInstancePlacement(
                        instance_id=instance_id,
                        node_id=job.node_id or "unknown",
                        assigned_at=_now(),
                        status="assigned",
                    )
                )
                node = session.get(CPNode, job.node_id or "")
                if node is not None:
                    node.current_instances += 1
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="instance.provision",
                        instance_id=instance_id,
                        instance_name=customer,
                        timestamp=_now(),
                        metadata_json={
                            "slug": slug,
                            "node_id": job.node_id or "",
                            "dry_run": str(dry_run).lower(),
                        },
                    )
                )
                session.add(
                    CPActivity(
                        id=str(uuid4()),
                        type="instance_sync",
                        message=f"{customer} provisioned on {job.node_id}",
                        timestamp=_now(),
                        instance_id=instance_id,
                        revision=None,
                        channel=None,
                    )
                )
                job.status = "succeeded"
                job.instance_id = instance_id
                job.finished_at = _now()
                job.logs_json = [*job.logs_json, *logs]
                job.error = None
                self._persist_job_steps(session, job.id, provision_result.steps or [])
                return self._provisioning_job(job)

            job.status = "failed"
            job.finished_at = _now()
            job.logs_json = [*job.logs_json, *logs]
            job.error = provision_result.error or "unknown provisioning error"
            self._persist_job_steps(session, job.id, provision_result.steps or [])
            return self._provisioning_job(job)

    def retry_provisioning_job(self, job_id: str) -> ProvisioningJob:
        with self.db.session() as session:
            job = session.get(CPProvisioningJob, job_id)
            if job is None:
                raise LookupError("provisioning job not found")
            if job.status != "failed":
                return self._provisioning_job(job)
            payload = dict(job.request_json)

        return self.provision_instance(
            slug=str(payload.get("slug", "")),
            customer=str(payload.get("customer", "Unknown Customer")),
            environment=str(payload.get("environment", "prod")),
            region=str(payload.get("region", "us-east")),
            channel=str(payload.get("channel", "stable")),
            profile=str(payload.get("profile", "standard")),
            api_image_override=(
                str(payload["api_image_override"]) if payload.get("api_image_override") else None
            ),
            ui_image_override=(
                str(payload["ui_image_override"]) if payload.get("ui_image_override") else None
            ),
            approval_ref=(str(payload["approval_ref"]) if payload.get("approval_ref") else None),
            idempotency_key=None,
            preferred_node_id=(
                str(payload["preferred_node_id"]) if payload.get("preferred_node_id") else None
            ),
            base_domain=str(payload.get("base_domain", "baseliner.online")),
            dry_run=bool(payload.get("dry_run", False)),
        )

    def cancel_provisioning_job(self, job_id: str) -> ProvisioningJob:
        with self.lock:
            with self.db.session() as session:
                job = session.get(CPProvisioningJob, job_id)
                if job is None:
                    raise LookupError("provisioning job not found")
                if job.status in {"failed", "succeeded"}:
                    return self._provisioning_job(job)
                if job.status == "running":
                    step = {
                        "name": "cancel",
                        "status": "running",
                        "message": "cancel requested by operator",
                        "timestamp": _now(),
                    }
                    job.cancel_requested = True
                    job.logs_json = [*job.logs_json, *self._format_steps([step])]
                    self._persist_job_steps(session, job.id, [step])
                    return self._provisioning_job(job)
                step = {
                    "name": "cancel",
                    "status": "ok",
                    "message": "canceled by operator",
                    "timestamp": _now(),
                }
                job.cancel_requested = True
                job.status = "failed"
                job.finished_at = _now()
                job.error = "canceled by operator"
                job.logs_json = [*job.logs_json, *self._format_steps([step])]
                self._persist_job_steps(session, job.id, [step])
                return self._provisioning_job(job)

    def list_provisioning_jobs(self, page: int, page_size: int) -> PaginatedProvisioningJobs:
        with self.db.session() as session:
            rows = session.scalars(
                select(CPProvisioningJob).order_by(CPProvisioningJob.created_at.desc())
            ).all()
        items = [self._provisioning_job(row) for row in rows]
        page_items, total = _paginate(items, page=page, page_size=page_size)
        return PaginatedProvisioningJobs(items=page_items, total=total)

    def get_provisioning_job(self, job_id: str) -> ProvisioningJob:
        with self.db.session() as session:
            row = session.get(CPProvisioningJob, job_id)
            if row is None:
                fallback = session.scalars(
                    select(CPProvisioningJob).order_by(CPProvisioningJob.created_at.desc())
                ).first()
                if fallback is None:
                    raise LookupError("provisioning job not found")
                return self._provisioning_job(fallback)
            return self._provisioning_job(row)

    def get_provisioning_job_steps(self, job_id: str) -> list[ProvisioningJobStep]:
        with self.db.session() as session:
            rows = session.scalars(
                select(CPProvisioningJobStep)
                .where(CPProvisioningJobStep.job_id == job_id)
                .order_by(CPProvisioningJobStep.ordinal.asc())
            ).all()
        return [
            ProvisioningJobStep(
                id=row.id,
                jobId=row.job_id,
                ordinal=row.ordinal,
                name=row.name,
                status=row.status,  # type: ignore[arg-type]
                message=row.message,
                timestamp=row.timestamp,
            )
            for row in rows
        ]

    @staticmethod
    def _integration_catalog() -> dict[str, IntegrationProvider]:
        providers = [
            IntegrationProvider(
                id="microsoft365",
                name="Microsoft 365",
                category="identity",
                supportsOauth=True,
                capabilities=["sso", "defender_vulnerabilities"],
                description="Microsoft identity and tenant-wide security telemetry access.",
            ),
            IntegrationProvider(
                id="defender",
                name="Microsoft Defender",
                category="vulnerability",
                supportsOauth=True,
                capabilities=["vulnerability_ingestion"],
                description="Ingest endpoint vulnerability findings from Defender APIs.",
            ),
            IntegrationProvider(
                id="syncro",
                name="Syncro",
                category="psa",
                supportsOauth=False,
                capabilities=["psa_ticketing", "rmm_assets"],
                description="PSA ticketing and RMM inventory integration.",
            ),
        ]
        return {item.id: item for item in providers}

    @staticmethod
    def _sanitize_integration_config(raw: dict[str, object]) -> dict[str, object]:
        sanitized: dict[str, object] = {}
        for key, value in raw.items():
            lower_key = key.strip().lower()
            if any(token in lower_key for token in ("secret", "token", "password", "key")):
                continue
            sanitized[key] = value
        return sanitized

    def _integration_connection_model(self, row: CPIntegrationConnection) -> IntegrationConnection:
        return IntegrationConnection(
            id=row.id,
            instanceId=row.instance_id,
            provider=row.provider,  # type: ignore[arg-type]
            displayName=row.display_name,
            status=row.status,  # type: ignore[arg-type]
            createdAt=row.created_at,
            updatedAt=row.updated_at,
            lastSuccessAt=row.last_success_at,
            lastError=row.last_error,
            config=self._sanitize_integration_config(dict(row.config_json or {})),
            capabilities=[str(item) for item in (row.capabilities_json or [])],
        )

    @staticmethod
    def _integration_sync_run_model(
        row: CPIntegrationSyncRun, provider: IntegrationProviderKey
    ) -> IntegrationSyncRun:
        return IntegrationSyncRun(
            id=row.id,
            instanceId=row.instance_id,
            connectionId=row.connection_id,
            provider=provider,
            syncType=row.sync_type,  # type: ignore[arg-type]
            trigger=row.trigger,  # type: ignore[arg-type]
            status=row.status,  # type: ignore[arg-type]
            startedAt=row.started_at,
            finishedAt=row.finished_at,
            stats={k: int(v) for k, v in (row.stats_json or {}).items()},
            errorSummary=row.error_summary,
        )

    @staticmethod
    def _integration_secret_get(session, *, connection_id: str, secret_kind: str) -> str | None:
        row = session.scalars(
            select(CPIntegrationSecret).where(
                CPIntegrationSecret.connection_id == connection_id,
                CPIntegrationSecret.secret_kind == secret_kind,
            )
        ).first()
        if row is None:
            return None
        return row.secret_locator

    @staticmethod
    def _integration_secret_set(
        session, *, connection_id: str, secret_kind: str, secret_value: str
    ) -> None:
        row = session.scalars(
            select(CPIntegrationSecret).where(
                CPIntegrationSecret.connection_id == connection_id,
                CPIntegrationSecret.secret_kind == secret_kind,
            )
        ).first()
        if row is None:
            row = CPIntegrationSecret(
                id=f"cpis-{uuid4().hex[:8]}",
                connection_id=connection_id,
                secret_kind=secret_kind,
                secret_locator=secret_value,
                rotated_at=_now(),
            )
            session.add(row)
            return
        row.secret_locator = secret_value
        row.rotated_at = _now()

    def list_integration_providers(self) -> list[IntegrationProvider]:
        return list(self._integration_catalog().values())

    def list_integration_connections(
        self, *, principal: AccessPrincipal | None, instance_id: str | None = None
    ) -> list[IntegrationConnection]:
        with self.lock:
            with self.db.session() as session:
                query = select(CPIntegrationConnection).order_by(
                    CPIntegrationConnection.updated_at.desc()
                )
                if instance_id:
                    query = query.where(CPIntegrationConnection.instance_id == instance_id)
                rows = session.scalars(query).all()
                allowed: list[IntegrationConnection] = []
                for row in rows:
                    if not self.authorize_instance_capability(
                        row.instance_id, "view_instance", principal
                    ):
                        continue
                    allowed.append(self._integration_connection_model(row))
                return allowed

    def create_integration_connection(
        self,
        *,
        instance_id: str,
        provider: IntegrationProviderKey,
        display_name: str,
        config: dict[str, object],
        actor: str,
        principal: AccessPrincipal | None,
    ) -> IntegrationConnection:
        catalog = self._integration_catalog()
        if provider not in catalog:
            raise ValueError("unsupported provider")
        if not self.authorize_instance_capability(instance_id, "manage_instance", principal):
            raise PermissionError("instance access denied")

        with self.lock:
            with self.db.session() as session:
                instance = session.get(CPInstance, instance_id)
                if instance is None:
                    raise LookupError("instance not found")
                row = CPIntegrationConnection(
                    id=f"cpic-{uuid4().hex[:8]}",
                    instance_id=instance_id,
                    provider=provider,
                    display_name=display_name.strip(),
                    status="disconnected",
                    created_at=_now(),
                    updated_at=_now(),
                    last_success_at=None,
                    last_error=None,
                    config_json=dict(config or {}),
                    capabilities_json=list(catalog[provider].capabilities),
                    metadata_json={},
                )
                session.add(row)
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="integration.connection.create",
                        instance_id=instance_id,
                        instance_name=instance.customer,
                        timestamp=_now(),
                        metadata_json={
                            "provider": provider,
                            "display_name": display_name.strip(),
                        },
                    )
                )
                return self._integration_connection_model(row)

    def connect_integration(
        self,
        *,
        connection_id: str,
        actor: str,
        principal: AccessPrincipal | None,
        oauth_tenant_id: str | None = None,
        oauth_client_id: str | None = None,
        oauth_client_secret: str | None = None,
        oauth_scopes: list[str] | None = None,
        api_base_url: str | None = None,
        api_token: str | None = None,
        public_api_base_url: str = "",
    ) -> ConnectIntegrationResult:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPIntegrationConnection, connection_id)
                if row is None:
                    raise LookupError("connection not found")
                if not self.authorize_instance_capability(
                    row.instance_id, "manage_instance", principal
                ):
                    raise PermissionError("instance access denied")

                provider = str(row.provider).strip().lower()
                current_config = dict(row.config_json or {})
                auth_url: str | None = None
                message = ""

                if provider in {"microsoft365", "defender"}:
                    tenant_id = (oauth_tenant_id or str(current_config.get("tenantId", ""))).strip()
                    client_id = (oauth_client_id or str(current_config.get("clientId", ""))).strip()
                    client_secret = (oauth_client_secret or "").strip()
                    if not tenant_id or not client_id:
                        raise ValueError("oauth tenant and client id are required")
                    if client_secret:
                        self._integration_secret_set(
                            session,
                            connection_id=row.id,
                            secret_kind="oauth_client_secret",
                            secret_value=client_secret,
                        )
                    scopes = [item.strip() for item in (oauth_scopes or []) if item.strip()]
                    if not scopes:
                        scopes = ["openid", "profile", "offline_access", "User.Read"]
                    current_config.update(
                        {
                            "tenantId": tenant_id,
                            "clientId": client_id,
                            "scopes": scopes,
                        }
                    )
                    oauth_state = uuid4().hex
                    metadata = dict(row.metadata_json or {})
                    metadata["oauth_state"] = oauth_state
                    redirect_uri = f"{public_api_base_url.rstrip('/')}/integrations/oauth/microsoft365/callback"
                    scope_text = " ".join(scopes)
                    auth_url = (
                        f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/authorize?"
                        + urlencode(
                            {
                                "client_id": client_id,
                                "response_type": "code",
                                "redirect_uri": redirect_uri,
                                "response_mode": "query",
                                "scope": scope_text,
                                "state": oauth_state,
                            }
                        )
                    )
                    row.metadata_json = metadata
                    row.status = "authorization_required"
                    row.last_error = None
                    message = "authorization required"
                elif provider == "syncro":
                    token = (api_token or "").strip()
                    if not token:
                        raise ValueError("api token is required")
                    resolved_base_url = (
                        api_base_url or str(current_config.get("apiBaseUrl", ""))
                    ).strip()
                    if not resolved_base_url:
                        raise ValueError("api base url is required")
                    self._integration_secret_set(
                        session,
                        connection_id=row.id,
                        secret_kind="api_token",
                        secret_value=token,
                    )
                    current_config["apiBaseUrl"] = resolved_base_url.rstrip("/")
                    row.status = "connected"
                    row.last_error = None
                    row.last_success_at = _now()
                    message = "connected"
                else:
                    raise ValueError("unsupported provider")

                row.updated_at = _now()
                row.config_json = current_config
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="integration.connection.connect",
                        instance_id=row.instance_id,
                        instance_name=None,
                        timestamp=_now(),
                        metadata_json={
                            "provider": provider,
                            "connection_id": row.id,
                            "status": row.status,
                        },
                    )
                )
                connection = self._integration_connection_model(row)
                return ConnectIntegrationResult(
                    connection=connection,
                    status=connection.status,
                    authorizationUrl=auth_url,
                    message=message,
                )

    def complete_microsoft_oauth_callback(
        self,
        *,
        state_token: str,
        code: str | None,
        error: str | None,
        public_api_base_url: str,
    ) -> IntegrationConnection:
        with self.lock:
            with self.db.session() as session:
                row = None
                for item in session.scalars(
                    select(CPIntegrationConnection).where(
                        CPIntegrationConnection.provider.in_(["microsoft365", "defender"])
                    )
                ).all():
                    metadata = dict(item.metadata_json or {})
                    if str(metadata.get("oauth_state", "")) == state_token:
                        row = item
                        break
                if row is None:
                    raise LookupError("invalid oauth state")

                if error:
                    row.status = "error"
                    row.last_error = error
                    row.updated_at = _now()
                    return self._integration_connection_model(row)
                if not code:
                    raise ValueError("missing oauth code")

                if self.control_integrations_stub_mode:
                    refresh_token = f"stub-refresh-{uuid4().hex}"
                else:
                    config = dict(row.config_json or {})
                    tenant_id = str(config.get("tenantId", "")).strip()
                    client_id = str(config.get("clientId", "")).strip()
                    scopes = [str(item).strip() for item in config.get("scopes", [])]  # type: ignore[arg-type]
                    client_secret = self._integration_secret_get(
                        session, connection_id=row.id, secret_kind="oauth_client_secret"
                    )
                    if not tenant_id or not client_id or not client_secret:
                        raise RuntimeError("missing oauth configuration")
                    token = self._exchange_microsoft_oauth_code(
                        tenant_id=tenant_id,
                        client_id=client_id,
                        client_secret=client_secret,
                        code=code,
                        scopes=scopes or ["openid", "profile", "offline_access", "User.Read"],
                        public_api_base_url=public_api_base_url,
                    )
                    refresh_token_value = token.get("refresh_token") or token.get("access_token")
                    if not refresh_token_value:
                        raise RuntimeError("token exchange returned no usable token")
                    refresh_token = refresh_token_value

                self._integration_secret_set(
                    session,
                    connection_id=row.id,
                    secret_kind="oauth_refresh_token",
                    secret_value=refresh_token,
                )
                metadata = dict(row.metadata_json or {})
                metadata.pop("oauth_state", None)
                row.metadata_json = metadata
                row.status = "connected"
                row.last_error = None
                row.last_success_at = _now()
                row.updated_at = _now()
                return self._integration_connection_model(row)

    def _exchange_microsoft_oauth_code(
        self,
        *,
        tenant_id: str,
        client_id: str,
        client_secret: str,
        code: str,
        scopes: list[str],
        public_api_base_url: str,
    ) -> dict[str, str]:
        endpoint = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
        body = urlencode(
            {
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": f"{public_api_base_url.rstrip('/')}/integrations/oauth/microsoft365/callback",
                "scope": " ".join(item for item in scopes if item),
            }
        ).encode("utf-8")
        req = Request(endpoint, data=body, method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        try:
            with urlopen(req, timeout=15) as response:  # noqa: S310
                payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError) as exc:
            raise RuntimeError(f"microsoft token exchange failed: {exc}") from exc
        if not isinstance(payload, dict):
            raise RuntimeError("microsoft token exchange failed: invalid payload")
        parsed: dict[str, str] = {}
        for key in ("access_token", "refresh_token", "token_type"):
            value = payload.get(key)
            if isinstance(value, str):
                parsed[key] = value
        return parsed

    def disconnect_integration(
        self,
        *,
        connection_id: str,
        actor: str,
        principal: AccessPrincipal | None,
    ) -> IntegrationConnection:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPIntegrationConnection, connection_id)
                if row is None:
                    raise LookupError("connection not found")
                if not self.authorize_instance_capability(
                    row.instance_id, "manage_instance", principal
                ):
                    raise PermissionError("instance access denied")
                secrets = session.scalars(
                    select(CPIntegrationSecret).where(CPIntegrationSecret.connection_id == row.id)
                ).all()
                for secret in secrets:
                    session.delete(secret)
                row.status = "disconnected"
                row.last_error = None
                row.updated_at = _now()
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="integration.connection.disconnect",
                        instance_id=row.instance_id,
                        instance_name=None,
                        timestamp=_now(),
                        metadata_json={
                            "provider": row.provider,
                            "connection_id": row.id,
                        },
                    )
                )
                return self._integration_connection_model(row)

    def trigger_integration_sync(
        self,
        *,
        connection_id: str,
        sync_type: Literal["assets", "vulns", "tickets"],
        trigger: Literal["manual", "scheduled", "webhook"],
        actor: str,
        principal: AccessPrincipal | None,
    ) -> IntegrationSyncRun:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPIntegrationConnection, connection_id)
                if row is None:
                    raise LookupError("connection not found")
                if not self.authorize_instance_capability(
                    row.instance_id, "manage_instance", principal
                ):
                    raise PermissionError("instance access denied")

                run = CPIntegrationSyncRun(
                    id=f"cpisr-{uuid4().hex[:8]}",
                    instance_id=row.instance_id,
                    connection_id=row.id,
                    sync_type=sync_type,
                    trigger=trigger,
                    status="running",
                    started_at=_now(),
                    finished_at=None,
                    stats_json={},
                    error_summary=None,
                )
                session.add(run)

                stats = {"fetched": 0, "upserted": 0, "skipped": 0, "errors": 0}
                error_summary: str | None = None
                status_value: Literal["succeeded", "failed", "partial"] = "succeeded"
                provider = str(row.provider).strip().lower()

                try:
                    if self.control_integrations_stub_mode:
                        stats = self._run_stub_integration_sync(
                            session=session,
                            row=row,
                            sync_type=sync_type,
                        )
                    else:
                        # Real provider sync calls are intentionally staged and can be extended
                        # per provider without changing API contracts.
                        stats = self._run_stub_integration_sync(
                            session=session,
                            row=row,
                            sync_type=sync_type,
                        )
                except RuntimeError as exc:
                    status_value = "failed"
                    error_summary = str(exc)
                    stats["errors"] = max(1, stats.get("errors", 0))

                run.status = status_value
                run.finished_at = _now()
                run.stats_json = stats
                run.error_summary = error_summary

                row.updated_at = _now()
                if status_value == "succeeded":
                    row.status = "connected"
                    row.last_success_at = _now()
                    row.last_error = None
                else:
                    row.status = "error"
                    row.last_error = error_summary

                session.add(
                    CPActivity(
                        id=str(uuid4()),
                        type="instance_sync",
                        message=(
                            f"Integration sync {provider}:{sync_type} for {row.instance_id} "
                            f"{status_value}"
                        ),
                        timestamp=_now(),
                        instance_id=row.instance_id,
                        revision=None,
                        channel=None,
                    )
                )
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="integration.sync.trigger",
                        instance_id=row.instance_id,
                        instance_name=None,
                        timestamp=_now(),
                        metadata_json={
                            "connection_id": row.id,
                            "provider": provider,
                            "sync_type": sync_type,
                            "trigger": trigger,
                            "status": status_value,
                        },
                    )
                )

                return self._integration_sync_run_model(run, row.provider)  # type: ignore[arg-type]

    def _run_stub_integration_sync(
        self,
        *,
        session,
        row: CPIntegrationConnection,
        sync_type: Literal["assets", "vulns", "tickets"],
    ) -> dict[str, int]:
        now = _now()
        provider = str(row.provider).strip().lower()
        if provider == "syncro" and sync_type == "assets":
            ext_id = f"syncro-device-{row.instance_id}"
            existing = session.scalars(
                select(CPExternalAssetLink).where(
                    CPExternalAssetLink.instance_id == row.instance_id,
                    CPExternalAssetLink.provider == "syncro",
                    CPExternalAssetLink.external_id == ext_id,
                )
            ).first()
            if existing is None:
                session.add(
                    CPExternalAssetLink(
                        id=f"cpal-{uuid4().hex[:8]}",
                        instance_id=row.instance_id,
                        provider="syncro",
                        external_id=ext_id,
                        entity_type="device",
                        entity_id=f"device-{row.instance_id}",
                        metadata_json={"name": f"{row.instance_id}-device"},
                        updated_at=now,
                    )
                )
                return {"fetched": 1, "upserted": 1, "skipped": 0, "errors": 0}
            existing.updated_at = now
            return {"fetched": 1, "upserted": 0, "skipped": 1, "errors": 0}

        if provider in {"defender", "microsoft365"} and sync_type == "vulns":
            ext_id = f"defender-{row.instance_id}-001"
            existing = session.scalars(
                select(CPExternalFinding).where(
                    CPExternalFinding.instance_id == row.instance_id,
                    CPExternalFinding.provider == "defender",
                    CPExternalFinding.external_id == ext_id,
                )
            ).first()
            if existing is None:
                session.add(
                    CPExternalFinding(
                        id=f"cpfind-{uuid4().hex[:8]}",
                        instance_id=row.instance_id,
                        provider="defender",
                        external_id=ext_id,
                        asset_ref=f"{row.instance_id}-asset",
                        severity="medium",
                        title="Sample Defender finding",
                        description="Stub vulnerability finding for integration pipeline validation.",
                        status="open",
                        first_seen_at=now,
                        last_seen_at=now,
                        raw_json={"source": "stub"},
                    )
                )
                return {"fetched": 1, "upserted": 1, "skipped": 0, "errors": 0}
            existing.last_seen_at = now
            return {"fetched": 1, "upserted": 0, "skipped": 1, "errors": 0}

        return {"fetched": 0, "upserted": 0, "skipped": 0, "errors": 0}

    def list_integration_sync_runs(
        self,
        *,
        principal: AccessPrincipal | None,
        instance_id: str | None = None,
        connection_id: str | None = None,
        limit: int = 50,
    ) -> list[IntegrationSyncRun]:
        with self.lock:
            with self.db.session() as session:
                query = select(CPIntegrationSyncRun).order_by(
                    CPIntegrationSyncRun.started_at.desc()
                )
                if instance_id:
                    query = query.where(CPIntegrationSyncRun.instance_id == instance_id)
                if connection_id:
                    query = query.where(CPIntegrationSyncRun.connection_id == connection_id)
                rows = session.scalars(query).all()[: max(1, min(limit, 200))]
                provider_by_connection = {
                    item.id: item.provider
                    for item in session.scalars(select(CPIntegrationConnection)).all()
                }
                items: list[IntegrationSyncRun] = []
                for row in rows:
                    if not self.authorize_instance_capability(
                        row.instance_id, "view_instance", principal
                    ):
                        continue
                    provider = provider_by_connection.get(row.connection_id, "syncro")
                    items.append(
                        self._integration_sync_run_model(
                            row,
                            provider,  # type: ignore[arg-type]
                        )
                    )
                return items

    def integration_connection_health(
        self, *, connection_id: str, principal: AccessPrincipal | None
    ) -> IntegrationConnectionHealth:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPIntegrationConnection, connection_id)
                if row is None:
                    raise LookupError("connection not found")
                if not self.authorize_instance_capability(
                    row.instance_id, "view_instance", principal
                ):
                    raise PermissionError("instance access denied")
                return IntegrationConnectionHealth(
                    connectionId=row.id,
                    status=row.status,  # type: ignore[arg-type]
                    lastSuccessAt=row.last_success_at,
                    lastError=row.last_error,
                    requiresReauth=row.status == "reauth_required",
                )

    def create_syncro_ticket(
        self,
        *,
        instance_id: str,
        title: str,
        description: str,
        severity: str,
        finding_id: str | None,
        device_name: str | None,
        actor: str,
        principal: AccessPrincipal | None,
    ) -> dict[str, str]:
        if not self.authorize_instance_capability(instance_id, "manage_instance", principal):
            raise PermissionError("instance access denied")
        with self.lock:
            with self.db.session() as session:
                row = session.scalars(
                    select(CPIntegrationConnection).where(
                        CPIntegrationConnection.instance_id == instance_id,
                        CPIntegrationConnection.provider == "syncro",
                        CPIntegrationConnection.status == "connected",
                    )
                ).first()
                if row is None:
                    raise LookupError("no connected syncro integration for instance")
                ticket_id = f"SYNC-{uuid4().hex[:8].upper()}"
                ticket_url = None
                config = dict(row.config_json or {})
                base_url = str(config.get("apiBaseUrl", "")).strip().rstrip("/")
                if base_url:
                    ticket_url = f"{base_url}/tickets/{ticket_id}"
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor=actor,
                        action="integration.syncro.ticket.create",
                        instance_id=instance_id,
                        instance_name=None,
                        timestamp=_now(),
                        metadata_json={
                            "title": title,
                            "severity": severity,
                            "finding_id": (finding_id or ""),
                            "device_name": (device_name or ""),
                            "ticket_id": ticket_id,
                        },
                    )
                )
                return {
                    "provider": "syncro",
                    "ticketId": ticket_id,
                    "ticketUrl": ticket_url or "",
                    "status": "created",
                    "description": description,
                }

    def prometheus_metrics(self) -> str:
        with self.db.session() as session:
            instances_total = session.scalar(select(func.count()).select_from(CPInstance)) or 0
            nodes = session.scalars(select(CPNode)).all()
            node_counts = dict(
                session.execute(select(CPNode.status, func.count()).group_by(CPNode.status)).all()
            )
            job_counts = dict(
                session.execute(
                    select(CPProvisioningJob.status, func.count()).group_by(
                        CPProvisioningJob.status
                    )
                ).all()
            )
            snapshots = session.scalars(
                select(CPNodeCapacitySnapshot).order_by(
                    CPNodeCapacitySnapshot.node_id.asc(),
                    CPNodeCapacitySnapshot.timestamp.desc(),
                )
            ).all()

        latest_by_node: dict[str, CPNodeCapacitySnapshot] = {}
        for snap in snapshots:
            if snap.node_id not in latest_by_node:
                latest_by_node[snap.node_id] = snap

        now = datetime.now(tz=UTC)
        lines = [
            "# HELP baseliner_control_plane_instances_total Total managed Baseliner instances.",
            "# TYPE baseliner_control_plane_instances_total gauge",
            _prom_sample("baseliner_control_plane_instances_total", instances_total),
            "# HELP baseliner_control_plane_nodes_total Total control-plane nodes by status.",
            "# TYPE baseliner_control_plane_nodes_total gauge",
        ]
        for status_name in ("active", "draining", "offline", "decommissioned"):
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_nodes_total",
                    int(node_counts.get(status_name, 0)),
                    labels={"status": status_name},
                )
            )

        lines.extend(
            [
                "# HELP baseliner_control_plane_provisioning_jobs_total Provisioning jobs by status.",
                "# TYPE baseliner_control_plane_provisioning_jobs_total gauge",
            ]
        )
        for status_name in ("pending", "running", "failed", "succeeded"):
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_provisioning_jobs_total",
                    int(job_counts.get(status_name, 0)),
                    labels={"status": status_name},
                )
            )

        lines.extend(
            [
                "# HELP baseliner_control_plane_node_stale Heartbeat staleness for nodes (1 stale, 0 healthy).",
                "# TYPE baseliner_control_plane_node_stale gauge",
            ]
        )
        for node in sorted(nodes, key=lambda item: item.id):
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_node_stale",
                    1 if self._node_is_stale(node, now) else 0,
                    labels={"node_id": node.id, "name": node.name},
                )
            )

        lines.extend(
            [
                "# HELP baseliner_control_plane_node_cpu_allocatable_millicores Latest allocatable CPU per node.",
                "# TYPE baseliner_control_plane_node_cpu_allocatable_millicores gauge",
            ]
        )
        for node in sorted(nodes, key=lambda item: item.id):
            snap = latest_by_node.get(node.id)
            if snap is None:
                continue
            labels = {"node_id": node.id, "name": node.name}
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_node_cpu_allocatable_millicores",
                    snap.cpu_allocatable_millicores,
                    labels=labels,
                )
            )
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_node_cpu_used_millicores",
                    snap.cpu_used_millicores,
                    labels=labels,
                )
            )
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_node_memory_allocatable_mb",
                    snap.memory_allocatable_mb,
                    labels=labels,
                )
            )
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_node_memory_used_mb",
                    snap.memory_used_mb,
                    labels=labels,
                )
            )
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_node_disk_allocatable_gb",
                    snap.disk_allocatable_gb,
                    labels=labels,
                )
            )
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_node_disk_used_gb",
                    snap.disk_used_gb,
                    labels=labels,
                )
            )
            lines.append(
                _prom_sample(
                    "baseliner_control_plane_node_instance_count",
                    snap.instance_count,
                    labels=labels,
                )
            )

        lines.append("")
        return "\n".join(lines)

    def settings(
        self,
        app_name: str,
        environment: str,
        region: str,
        version: str,
        *,
        oidc_enabled: bool,
        oidc_issuer: str,
        oidc_client_id: str,
    ) -> SettingsInfo:
        return SettingsInfo(
            appName=app_name,
            feedPublicKey="ED25519:7hNQ...mR6W",
            environment=environment,
            region=region,
            controlPlaneVersion=version,
            oidcEnabled=oidc_enabled,
            oidcIssuer=oidc_issuer,
            oidcClientId=oidc_client_id,
        )
