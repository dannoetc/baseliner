from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy import (
    CHAR,
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB as PG_JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, synonym
from sqlalchemy.types import TypeDecorator

from baseliner_server.core.tenancy import DEFAULT_TENANT_ID

from .base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class GUID(TypeDecorator):
    """
    Cross-database GUID/UUID type.

    - Postgres: UUID(as_uuid=True)
    - SQLite:   CHAR(36) storing string UUIDs
    """

    impl = CHAR
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(PG_UUID(as_uuid=True))
        return dialect.type_descriptor(CHAR(36))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if dialect.name == "postgresql":
            # PG driver understands uuid.UUID when as_uuid=True
            return value
        # SQLite: store as string
        if isinstance(value, uuid.UUID):
            return str(value)
        return str(uuid.UUID(str(value)))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        return uuid.UUID(str(value))


# Portable JSON column:
# - Postgres: JSONB
# - SQLite: JSON (stored as TEXT; SQLAlchemy handles serialization)
JSON_COL = PG_JSONB().with_variant(JSON(), "sqlite")


class AssignmentMode(str, enum.Enum):
    audit = "audit"
    enforce = "enforce"


class RunStatus(str, enum.Enum):
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    partial = "partial"


class RunKind(str, enum.Enum):
    apply = "apply"
    heartbeat = "heartbeat"


class StepStatus(str, enum.Enum):
    not_run = "not_run"
    ok = "ok"
    fail = "fail"
    skipped = "skipped"


class LogLevel(str, enum.Enum):
    debug = "debug"
    info = "info"
    warning = "warning"
    error = "error"


class DeviceStatus(str, enum.Enum):
    active = "active"
    deactivated = "deactivated"
    deleted = "deleted"


class AdminScope(str, enum.Enum):
    superadmin = "superadmin"
    tenant_admin = "tenant_admin"


class MembershipRole(str, enum.Enum):
    owner = "owner"
    admin = "admin"
    member = "member"


class DeviceGroupMembershipMode(str, enum.Enum):
    static = "static"
    dynamic = "dynamic"


class SoftwareLibraryScope(str, enum.Enum):
    global_ = "global"
    local = "local"
    tenant = "tenant"  # legacy alias


class SoftwareLibrarySupportTier(str, enum.Enum):
    supported = "supported"
    community = "community"
    local = "local"


class SoftwareVersionStatus(str, enum.Enum):
    draft = "draft"
    published = "published"
    deprecated = "deprecated"


class ScriptLibraryScope(str, enum.Enum):
    global_ = "global"
    local = "local"


class ScriptLibrarySupportTier(str, enum.Enum):
    supported = "supported"
    community = "community"
    local = "local"


class ScriptVersionStatus(str, enum.Enum):
    draft = "draft"
    published = "published"
    deprecated = "deprecated"


class FeedChannel(str, enum.Enum):
    stable = "stable"
    beta = "beta"


class SoftwareSourceType(str, enum.Enum):
    winget = "winget"
    powershell = "powershell"


class DeviceCommandType(str, enum.Enum):
    trigger_run = "trigger_run"
    one_off = "one_off"
    run_library_script = "run_library_script"
    agent_update = "agent_update"
    force_full_sweep = "force_full_sweep"


class DeviceCommandStatus(str, enum.Enum):
    pending = "pending"
    leased = "leased"
    succeeded = "succeeded"
    failed = "failed"
    canceled = "canceled"
    expired = "expired"


class WebhookDeliveryStatus(str, enum.Enum):
    pending = "pending"
    sent = "sent"
    failed = "failed"
    permanent_failed = "permanent_failed"


class ControlSeverity(str, enum.Enum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"


class ComplianceExceptionStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    revoked = "revoked"


class ComplianceWaiverType(str, enum.Enum):
    temporary = "temporary"
    indefinite = "indefinite"


class EvidenceExportStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"


class ProofRecordStatus(str, enum.Enum):
    noncompliant = "noncompliant"
    remediated = "remediated"
    validated_compliant = "validated_compliant"


class ExposureWindowStatus(str, enum.Enum):
    open = "open"
    remediated = "remediated"
    waived = "waived"


class ComplianceJobType(str, enum.Enum):
    snapshot = "snapshot"
    monthly_export = "monthly_export"


class ComplianceJobStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    devices: Mapped[list["Device"]] = relationship(back_populates="tenant")
    device_groups: Mapped[list["DeviceGroup"]] = relationship(back_populates="tenant")
    dynamic_groups: Mapped[list["DynamicGroup"]] = relationship(back_populates="tenant")
    auth_tokens: Mapped[list["DeviceAuthToken"]] = relationship(back_populates="tenant")
    enroll_tokens: Mapped[list["EnrollToken"]] = relationship(back_populates="tenant")
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="tenant")
    policies: Mapped[list["Policy"]] = relationship(back_populates="tenant")
    assignments: Mapped[list["PolicyAssignment"]] = relationship(back_populates="tenant")
    runs: Mapped[list["Run"]] = relationship(back_populates="tenant")
    run_items: Mapped[list["RunItem"]] = relationship(back_populates="tenant")
    log_events: Mapped[list["LogEvent"]] = relationship(back_populates="tenant")
    controls: Mapped[list["Control"]] = relationship(back_populates="tenant")
    policy_resource_controls: Mapped[list["PolicyResourceControl"]] = relationship(
        back_populates="tenant"
    )
    compliance_exceptions: Mapped[list["ComplianceException"]] = relationship(
        back_populates="tenant"
    )
    evidence_exports: Mapped[list["EvidenceExport"]] = relationship(back_populates="tenant")
    proof_records: Mapped[list["ProofRecord"]] = relationship(back_populates="tenant")
    exposure_windows: Mapped[list["ExposureWindow"]] = relationship(back_populates="tenant")
    compliance_jobs: Mapped[list["ComplianceJob"]] = relationship(back_populates="tenant")
    oidc_settings: Mapped["TenantOIDCSettings | None"] = relationship(
        back_populates="tenant", uselist=False
    )
    integration_connections: Mapped[list["TenantIntegrationConnection"]] = relationship(
        back_populates="tenant"
    )
    integration_sync_runs: Mapped[list["TenantIntegrationSyncRun"]] = relationship(
        back_populates="tenant"
    )
    integration_assets: Mapped[list["TenantIntegrationAsset"]] = relationship(
        back_populates="tenant"
    )
    integration_findings: Mapped[list["TenantIntegrationFinding"]] = relationship(
        back_populates="tenant"
    )
    integration_insights: Mapped[list["TenantIntegrationInsight"]] = relationship(
        back_populates="tenant"
    )
    onboarding_plans: Mapped[list["OnboardingPlan"]] = relationship(back_populates="tenant")
    dashboard_triage_states: Mapped[list["DashboardTriageState"]] = relationship(
        back_populates="tenant"
    )
    incident_records: Mapped[list["IncidentRecord"]] = relationship(back_populates="tenant")
    incident_actions: Mapped[list["IncidentAction"]] = relationship(back_populates="tenant")
    incident_action_queue_items: Mapped[list["IncidentActionQueue"]] = relationship(
        back_populates="tenant"
    )
    remediation_bindings: Mapped[list["RemediationBinding"]] = relationship(back_populates="tenant")
    report_presets: Mapped[list["ReportPreset"]] = relationship(back_populates="tenant")
    report_cache_entries: Mapped[list["ReportCacheEntry"]] = relationship(back_populates="tenant")

    __table_args__ = (Index("ix_tenants_name", "name"),)


class TenantOIDCSettings(Base):
    __tablename__ = "tenant_oidc_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        primary_key=True,
    )

    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    issuer_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_secret_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    scopes: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_claim: Mapped[str | None] = mapped_column(String(128), nullable=True)
    name_claim: Mapped[str | None] = mapped_column(String(128), nullable=True)
    groups_claim: Mapped[str | None] = mapped_column(String(128), nullable=True)

    allowed_domains: Mapped[list[str]] = mapped_column(JSON_COL, nullable=False, default=list)
    required_groups: Mapped[list[str]] = mapped_column(JSON_COL, nullable=False, default=list)
    role_mappings: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    tenant: Mapped["Tenant"] = relationship(back_populates="oidc_settings")

    __table_args__ = (Index("ix_tenant_oidc_settings_tenant_id", "tenant_id"),)


class TenantIntegrationConnection(Base):
    __tablename__ = "tenant_integration_connections"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="disconnected")
    config: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    secrets_enc: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    secret_key_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    secret_key_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_secret_saved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_secret_saved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_sync_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    tenant: Mapped["Tenant"] = relationship(back_populates="integration_connections")

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "provider", name="uq_tenant_integration_connections_tenant_provider"
        ),
        Index("ix_tenant_integration_connections_tenant_id", "tenant_id"),
        Index("ix_tenant_integration_connections_tenant_provider", "tenant_id", "provider"),
    )


class TenantIntegrationSyncRun(Base):
    __tablename__ = "tenant_integration_sync_runs"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenant_integration_connections.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    sync_type: Mapped[str] = mapped_column(String(64), nullable=False, default="full")
    trigger: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    stats: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    tenant: Mapped["Tenant"] = relationship(back_populates="integration_sync_runs")

    __table_args__ = (
        Index("ix_tenant_integration_sync_runs_tenant_created", "tenant_id", "created_at"),
        Index("ix_tenant_integration_sync_runs_tenant_status", "tenant_id", "status"),
        Index("ix_tenant_integration_sync_runs_tenant_available", "tenant_id", "available_at"),
        Index(
            "ix_tenant_integration_sync_runs_connection_created",
            "connection_id",
            "created_at",
        ),
    )


class TenantIntegrationAsset(Base):
    __tablename__ = "tenant_integration_assets"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenant_integration_connections.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(64), nullable=False)
    external_id: Mapped[str] = mapped_column(String(256), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="integration_assets")

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "provider",
            "asset_type",
            "external_id",
            name="uq_tenant_integration_assets_tenant_provider_type_external",
        ),
        Index("ix_tenant_integration_assets_tenant_provider", "tenant_id", "provider"),
        Index(
            "ix_tenant_integration_assets_tenant_provider_type",
            "tenant_id",
            "provider",
            "asset_type",
        ),
    )


class TenantIntegrationFinding(Base):
    __tablename__ = "tenant_integration_findings"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenant_integration_connections.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    finding_key: Mapped[str] = mapped_column(String(256), nullable=False)
    control_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    asset_external_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    evidence: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="integration_findings")

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "provider",
            "finding_key",
            name="uq_tenant_integration_findings_tenant_provider_key",
        ),
        Index("ix_tenant_integration_findings_tenant_provider", "tenant_id", "provider"),
        Index(
            "ix_tenant_integration_findings_tenant_provider_status",
            "tenant_id",
            "provider",
            "status",
        ),
    )


class TenantIntegrationInsight(Base):
    __tablename__ = "tenant_integration_insights"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenant_integration_connections.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    insight_key: Mapped[str] = mapped_column(String(256), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="software_update")
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    priority_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    affected_asset_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    affected_finding_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    software_vendor: Mapped[str | None] = mapped_column(String(128), nullable=True)
    software_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    software_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    recommended_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    recommended_action_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recommended_action_payload: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    tenant: Mapped["Tenant"] = relationship(back_populates="integration_insights")

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "provider",
            "insight_key",
            name="uq_tenant_integration_insights_tenant_provider_key",
        ),
        Index("ix_tenant_integration_insights_tenant_provider", "tenant_id", "provider"),
        Index(
            "ix_tenant_integration_insights_tenant_provider_status",
            "tenant_id",
            "provider",
            "status",
        ),
        Index(
            "ix_tenant_integration_insights_tenant_provider_priority",
            "tenant_id",
            "provider",
            "priority_score",
        ),
    )


class AgentRelease(Base):
    __tablename__ = "agent_releases"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="stable")
    artifact_storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    installer_kind: Mapped[str] = mapped_column(
        String(64), nullable=False, default="powershell_installer"
    )
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON_COL, nullable=False, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_id", "version", name="uq_agent_releases_tenant_version"),
        Index("ix_agent_releases_tenant_channel", "tenant_id", "channel"),
        Index("ix_agent_releases_tenant_active", "tenant_id", "active"),
    )


class AgentReleaseRollout(Base):
    __tablename__ = "agent_release_rollouts"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    release_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("agent_releases.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    strategy_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    summary_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    current_wave: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_wave_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pause_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)

    __table_args__ = (
        Index("ix_agent_release_rollouts_tenant_status", "tenant_id", "status"),
        Index("ix_agent_release_rollouts_release_created", "release_id", "created_at"),
    )


class AgentReleaseRolloutTarget(Base):
    __tablename__ = "agent_release_rollout_targets"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    rollout_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("agent_release_rollouts.id", ondelete="CASCADE"),
        nullable=False,
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
    )
    wave: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    command_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(),
        ForeignKey("device_commands.id", ondelete="SET NULL"),
        nullable=True,
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (
        UniqueConstraint(
            "rollout_id",
            "device_id",
            name="uq_agent_release_rollout_targets_rollout_device",
        ),
        Index("ix_agent_release_rollout_targets_rollout_wave", "rollout_id", "wave"),
        Index(
            "ix_agent_release_rollout_targets_rollout_wave_status",
            "rollout_id",
            "wave",
            "status",
        ),
        Index(
            "ix_agent_release_rollout_targets_device_rollout",
            "device_id",
            "rollout_id",
        ),
    )


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="devices")

    # Agent-provided stable key (e.g., hash of SMBIOS UUID + serial, etc.)
    device_key: Mapped[str] = mapped_column(String(128), nullable=False)

    hostname: Mapped[str | None] = mapped_column(String(255), nullable=True)
    os: Mapped[str | None] = mapped_column(String(64), nullable=True)  # "windows"
    os_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    arch: Mapped[str | None] = mapped_column(String(32), nullable=True)  # "x64"
    agent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)

    tags: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    device_attributes: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    enrolled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Policy invalidation tracking: set when device's effective policy should be recalculated
    # (e.g., when added to a group with assignments, or when an assignment changes)
    policy_invalidated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    policy_cache_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Store only a hash of the device auth token
    auth_token_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    # Lifecycle
    status: Mapped[DeviceStatus] = mapped_column(
        Enum(DeviceStatus), nullable=False, default=DeviceStatus.active
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Token revocation support (admin lifecycle).
    token_revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_auth_token_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)

    auth_tokens: Mapped[list["DeviceAuthToken"]] = relationship(
        back_populates="device", cascade="all, delete-orphan", order_by="DeviceAuthToken.created_at"
    )

    runs: Mapped[list["Run"]] = relationship(back_populates="device", cascade="all, delete-orphan")
    assignments: Mapped[list["PolicyAssignment"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )

    group_memberships: Mapped[list["DeviceGroupMembership"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "device_key", name="uq_devices_tenant_id_device_key"),
        Index("ix_devices_tenant_id", "tenant_id"),
        Index("ix_devices_last_seen_at", "last_seen_at"),
        Index("ix_devices_status", "status"),
        Index("ix_devices_token_revoked_at", "token_revoked_at"),
        Index("ix_devices_policy_invalidated_at", "policy_invalidated_at"),
        Index("ix_devices_policy_cache_generation", "policy_cache_generation"),
        Index("ix_devices_device_attributes", "device_attributes", postgresql_using="gin"),
    )


class DeviceOfflineState(Base):
    __tablename__ = "device_offline_states"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )

    is_offline: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    offline_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_emitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_event_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    device: Mapped["Device"] = relationship()

    __table_args__ = (
        UniqueConstraint("device_id", name="uq_device_offline_states_device_id"),
        Index("ix_device_offline_states_tenant_id", "tenant_id"),
        Index("ix_device_offline_states_device_id", "device_id"),
        Index("ix_device_offline_states_is_offline", "is_offline"),
    )


class DeviceGroup(Base):
    __tablename__ = "device_groups"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    membership_mode: Mapped[DeviceGroupMembershipMode] = mapped_column(
        Enum(DeviceGroupMembershipMode),
        nullable=False,
        default=DeviceGroupMembershipMode.static,
        server_default=DeviceGroupMembershipMode.static.value,
    )
    expression_ast: Mapped[dict | None] = mapped_column(JSON_COL, nullable=True)
    expression_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    owner: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    is_active: Mapped[bool] = mapped_column(
        "active",
        Boolean,
        nullable=False,
        default=True,
        server_default=sa.text("true"),
    )
    integration_managed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=sa.text("false"),
    )
    integration_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    integration_external_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    integration_last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    integration_metadata: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="device_groups")
    memberships: Mapped[list["DeviceGroupMembership"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    assignments: Mapped[list["PolicyAssignment"]] = relationship(back_populates="group")
    field_index: Mapped[list["DeviceGroupFieldIndex"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_device_groups_tenant_name"),
        UniqueConstraint(
            "tenant_id",
            "integration_provider",
            "integration_external_id",
            name="uq_device_groups_tenant_integration_external",
        ),
        Index(
            "ix_device_groups_tenant_integration_managed_provider",
            "tenant_id",
            "integration_managed",
            "integration_provider",
        ),
    )

    # Backwards compatibility alias used by API payloads
    active = synonym("is_active")


class DeviceGroupMembership(Base):
    __tablename__ = "device_group_memberships"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("device_groups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    matched: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[dict | None] = mapped_column(JSON_COL, nullable=True)
    group_expression_version: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    tenant: Mapped["Tenant"] = relationship()
    group: Mapped["DeviceGroup"] = relationship(back_populates="memberships")
    device: Mapped["Device"] = relationship(back_populates="group_memberships")

    __table_args__ = (
        UniqueConstraint("group_id", "device_id", name="uq_device_group_memberships_group_device"),
        Index("ix_device_group_memberships_group_matched", "group_id", "matched"),
    )


class DeviceGroupFieldIndex(Base):
    __tablename__ = "device_group_field_index"

    group_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("device_groups.id", ondelete="CASCADE"),
        primary_key=True,
    )
    field_path: Mapped[str] = mapped_column(Text, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    group: Mapped["DeviceGroup"] = relationship(back_populates="field_index")

    __table_args__ = (Index("ix_device_group_field_index_field_path", "field_path"),)


class DynamicGroup(Base):
    __tablename__ = "dynamic_groups"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    expression_ast: Mapped[dict] = mapped_column(JSON_COL, nullable=False)
    owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=sa.text("true"),
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="dynamic_groups")
    memberships: Mapped[list["DynamicGroupMembership"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    field_index: Mapped[list["DynamicGroupFieldIndex"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_dynamic_groups_tenant_name"),)


class DynamicGroupMembership(Base):
    __tablename__ = "dynamic_group_memberships"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("dynamic_groups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    matched: Mapped[bool] = mapped_column(Boolean, nullable=False)
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[dict | None] = mapped_column(JSON_COL, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship()
    group: Mapped["DynamicGroup"] = relationship(back_populates="memberships")
    device: Mapped["Device"] = relationship()

    __table_args__ = (
        UniqueConstraint("group_id", "device_id", name="uq_dynamic_group_memberships_group_device"),
        Index("ix_dynamic_group_memberships_group_matched", "group_id", "matched"),
    )


class DynamicGroupFieldIndex(Base):
    __tablename__ = "dynamic_group_field_index"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("dynamic_groups.id", ondelete="CASCADE"),
        nullable=False,
    )
    field_path: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    group: Mapped["DynamicGroup"] = relationship(back_populates="field_index")

    __table_args__ = (Index("ix_dynamic_group_field_index_field_path", "field_path"),)


class DeviceCommand(Base):
    __tablename__ = "device_commands"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )

    type: Mapped[DeviceCommandType] = mapped_column(Enum(DeviceCommandType), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)

    status: Mapped[DeviceCommandStatus] = mapped_column(
        Enum(DeviceCommandStatus), nullable=False, default=DeviceCommandStatus.pending
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    leased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    leased_by_device_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)

    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_progress_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_progress_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    output: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_device_commands_tenant_id", "tenant_id"),
        Index("ix_device_commands_device_id", "device_id"),
        Index("ix_device_commands_status", "status"),
        Index("ix_device_commands_status_priority_created", "status", "priority", "created_at"),
        Index("ix_device_commands_expires_at", "expires_at"),
        Index("ix_device_commands_lease_expires_at", "lease_expires_at"),
    )


class DeviceCommandEvent(Base):
    __tablename__ = "device_command_events"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    command_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("device_commands.id", ondelete="CASCADE"),
        nullable=False,
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    phase: Mapped[str] = mapped_column(String(32), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (
        Index(
            "ix_device_command_events_tenant_command_sequence",
            "tenant_id",
            "command_id",
            "sequence",
        ),
        Index(
            "ix_device_command_events_tenant_command_created",
            "tenant_id",
            "command_id",
            "created_at",
        ),
    )


class DeviceAuthToken(Base):
    __tablename__ = "device_auth_tokens"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="auth_tokens")

    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )

    # Store only a hash of the device auth token (unique across all devices).
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Last time this token successfully authenticated a device report (or other gated call).
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Link to the successor token (when rotated).
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("device_auth_tokens.id", ondelete="SET NULL"), nullable=True
    )

    device: Mapped["Device"] = relationship(back_populates="auth_tokens", foreign_keys=[device_id])

    __table_args__ = (
        Index("ix_device_auth_tokens_tenant_id", "tenant_id"),
        Index("ix_device_auth_tokens_device_id_created_at", "device_id", "created_at"),
        Index("ix_device_auth_tokens_token_hash", "token_hash"),
        Index("ix_device_auth_tokens_revoked_at", "revoked_at"),
    )


class EnrollToken(Base):
    __tablename__ = "enroll_tokens"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="enroll_tokens")

    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)

    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="single")
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uses_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    allowed_prefix: Mapped[str | None] = mapped_column(String(128), nullable=True)
    allowed_tags: Mapped[list[str] | None] = mapped_column(JSON_COL, nullable=True)
    # Deprecated: plaintext storage for bulk secrets (kept for migration fallback).
    bulk_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bulk_secret_encrypted: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    device_group_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("device_groups.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    used_by_device_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("devices.id", ondelete="SET NULL"), nullable=True
    )

    issued_by_admin_key_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("admin_keys.id", ondelete="SET NULL"), nullable=True
    )

    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_enroll_tokens_tenant_id", "tenant_id"),
        Index("ix_enroll_tokens_created_at", "created_at"),
        Index("ix_enroll_tokens_used_at", "used_at"),
        Index("ix_enroll_tokens_revoked_at", "revoked_at"),
        Index("ix_enroll_tokens_expires_at", "expires_at"),
    )


class AdminKey(Base):
    __tablename__ = "admin_keys"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship()

    key_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    scope: Mapped[AdminScope] = mapped_column(
        Enum(AdminScope), nullable=False, default=AdminScope.tenant_admin
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_id", "key_hash", name="uq_admin_keys_tenant_id_key_hash"),
        Index("ix_admin_keys_tenant_id", "tenant_id"),
        Index("ix_admin_keys_revoked_at", "revoked_at"),
    )


class ServiceApiKey(Base):
    __tablename__ = "service_api_keys"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )

    tenant: Mapped["Tenant"] = relationship()

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    prefix: Mapped[str] = mapped_column(String(32), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON_COL, nullable=False, default=list)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_by_actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    created_by_actor_id: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "prefix", name="uq_service_api_keys_tenant_prefix"),
        Index("ix_service_api_keys_tenant_id", "tenant_id"),
        Index("ix_service_api_keys_prefix", "prefix"),
        Index("ix_service_api_keys_revoked_at", "revoked_at"),
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True, unique=True)
    display_name: Mapped[str | None] = mapped_column(String(320), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    oidc_identities: Mapped[list["OIDCIdentity"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    memberships: Mapped[list["TenantMembership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class OIDCIdentity(Base):
    __tablename__ = "oidc_identities"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    issuer: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    user: Mapped[User] = relationship(back_populates="oidc_identities")

    __table_args__ = (UniqueConstraint("issuer", "subject", name="uq_oidc_issuer_subject"),)


class TenantMembership(Base):
    __tablename__ = "tenant_memberships"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("tenants.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[MembershipRole] = mapped_column(
        Enum(MembershipRole, name="membershiprole"), nullable=False, default=MembershipRole.member
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    user: Mapped[User] = relationship(back_populates="memberships")
    tenant: Mapped[Tenant] = relationship(backref="memberships")

    __table_args__ = (
        UniqueConstraint("user_id", "tenant_id", name="uq_tenant_memberships_user_tenant"),
        Index("ix_tenant_memberships_user_id", "user_id"),
        Index("ix_tenant_memberships_tenant_id", "tenant_id"),
    )


class ScriptLibraryItem(Base):
    __tablename__ = "script_library_items"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)

    scope: Mapped[ScriptLibraryScope] = mapped_column(
        Enum(
            ScriptLibraryScope,
            name="scriptlibraryscope",
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=ScriptLibraryScope.local,
    )

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
    )

    tenant: Mapped["Tenant"] = relationship()

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    support_tier: Mapped[ScriptLibrarySupportTier] = mapped_column(
        Enum(ScriptLibrarySupportTier, name="scriptlibrarysupporttier"),
        nullable=False,
        default=ScriptLibrarySupportTier.local,
    )
    deprecated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    origin_item_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("script_library_items.id", ondelete="SET NULL"), nullable=True
    )
    origin_version_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("script_library_versions.id", ondelete="SET NULL"), nullable=True
    )
    latest_published_version_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("script_library_versions.id", ondelete="SET NULL"), nullable=True
    )
    language: Mapped[str] = mapped_column(
        Enum("powershell", name="scriptlanguage", values_callable=lambda x: ["powershell"]),
        nullable=False,
        default="powershell",
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    created_by_actor_type: Mapped[str] = mapped_column(String(32), nullable=False, default="system")
    created_by_actor_id: Mapped[str] = mapped_column(String(64), nullable=False, default="system")

    versions: Mapped[list["ScriptLibraryVersion"]] = relationship(
        back_populates="script_item",
        cascade="all, delete-orphan",
        foreign_keys="ScriptLibraryVersion.script_item_id",
    )
    latest_published_version: Mapped["ScriptLibraryVersion | None"] = relationship(
        foreign_keys=[latest_published_version_id],
    )
    origin_version: Mapped["ScriptLibraryVersion | None"] = relationship(
        foreign_keys=[origin_version_id],
    )

    __table_args__ = (
        CheckConstraint(
            "((scope = 'global' AND tenant_id IS NULL) OR (scope = 'local' AND tenant_id IS NOT NULL))",
            name="ck_script_library_items_scope_tenant",
        ),
        CheckConstraint(
            "((scope = 'local') OR (origin_item_id IS NULL AND origin_version_id IS NULL))",
            name="ck_script_library_origin_only_local",
        ),
        Index("ix_script_library_items_scope", "scope"),
        Index("ix_script_library_items_tenant_id", "tenant_id"),
        Index("ix_script_library_items_name", "name"),
        Index("ix_script_library_items_active", "active"),
    )


class ScriptLibraryVersion(Base):
    __tablename__ = "script_library_versions"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    script_item_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("script_library_items.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[ScriptVersionStatus] = mapped_column(
        Enum(ScriptVersionStatus, name="scriptversionstatus"),
        nullable=False,
        default=ScriptVersionStatus.draft,
    )
    feed_channel: Mapped[FeedChannel] = mapped_column(
        Enum(FeedChannel, name="feedchannel"),
        nullable=False,
        default=FeedChannel.stable,
    )
    message: Mapped[str | None] = mapped_column(Text, nullable=True)

    script_item: Mapped[ScriptLibraryItem] = relationship(
        back_populates="versions", foreign_keys=[script_item_id]
    )

    __table_args__ = (
        Index("ix_script_library_versions_script_item_id", "script_item_id"),
        Index("ix_script_library_versions_status", "status"),
    )


class SoftwareLibraryItem(Base):
    __tablename__ = "software_library_items"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)

    scope: Mapped[SoftwareLibraryScope] = mapped_column(
        Enum(
            SoftwareLibraryScope,
            name="softwarelibraryscope",
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=SoftwareLibraryScope.local,
    )

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=True,
    )

    tenant: Mapped["Tenant"] = relationship()

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    publisher: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    support_tier: Mapped[SoftwareLibrarySupportTier] = mapped_column(
        Enum(SoftwareLibrarySupportTier, name="softwarelibrarysupporttier"),
        nullable=False,
        default=SoftwareLibrarySupportTier.local,
    )
    origin_item_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("software_library_items.id", ondelete="SET NULL"), nullable=True
    )
    origin_version_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("software_library_versions.id", ondelete="SET NULL"), nullable=True
    )
    latest_published_version_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("software_library_versions.id", ondelete="SET NULL"), nullable=True
    )
    deprecated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    deprecated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    source_type: Mapped[SoftwareSourceType] = mapped_column(
        Enum(SoftwareSourceType, name="softwaresourcetype"),
        nullable=False,
    )

    # Winget
    winget_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    winget_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    winget_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pre_install_script_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("script_library_items.id", ondelete="SET NULL"), nullable=True
    )
    post_install_script_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("script_library_items.id", ondelete="SET NULL"), nullable=True
    )

    # PowerShell
    ps_script: Mapped[str | None] = mapped_column(Text, nullable=True)
    ps_uninstall_script: Mapped[str | None] = mapped_column(Text, nullable=True)
    detect_script: Mapped[str | None] = mapped_column(Text, nullable=True)

    install_timeout_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    created_by_actor_type: Mapped[str] = mapped_column(String(32), nullable=False, default="system")
    created_by_actor_id: Mapped[str] = mapped_column(String(64), nullable=False, default="system")

    last_validated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_validation_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    latest_published_version: Mapped["SoftwareLibraryVersion | None"] = relationship(
        "SoftwareLibraryVersion",
        foreign_keys=[latest_published_version_id],
        post_update=True,
    )
    origin_version: Mapped["SoftwareLibraryVersion | None"] = relationship(
        "SoftwareLibraryVersion", foreign_keys=[origin_version_id], post_update=True
    )
    versions: Mapped[list["SoftwareLibraryVersion"]] = relationship(
        "SoftwareLibraryVersion",
        back_populates="software_item",
        cascade="all, delete-orphan",
        foreign_keys="SoftwareLibraryVersion.software_item_id",
    )

    __table_args__ = (
        CheckConstraint(
            "((scope = 'global' AND tenant_id IS NULL) OR (scope = 'local' AND tenant_id IS NOT NULL) OR (scope='tenant' AND tenant_id IS NOT NULL))",
            name="ck_software_library_items_scope_tenant",
        ),
        Index("ix_software_library_items_scope", "scope"),
        Index("ix_software_library_items_tenant_id", "tenant_id"),
        Index("ix_software_library_items_source_type", "source_type"),
        Index("ix_software_library_items_name", "name"),
        Index("ix_software_library_items_pre_install_script_id", "pre_install_script_id"),
        Index("ix_software_library_items_post_install_script_id", "post_install_script_id"),
    )


class SoftwareLibraryVersion(Base):
    __tablename__ = "software_library_versions"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    software_item_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("software_library_items.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[SoftwareVersionStatus] = mapped_column(
        Enum(SoftwareVersionStatus, name="softwareversionstatus"),
        nullable=False,
        default=SoftwareVersionStatus.draft,
    )
    feed_channel: Mapped[FeedChannel] = mapped_column(
        Enum(FeedChannel, name="feedchannel"),
        nullable=False,
        default=FeedChannel.stable,
    )
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    definition_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    definition_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)

    software_item: Mapped[SoftwareLibraryItem] = relationship(
        back_populates="versions", foreign_keys=[software_item_id]
    )

    __table_args__ = (
        Index("ix_software_library_versions_item_id", "software_item_id"),
        Index("ix_software_library_versions_status", "status"),
    )


class FeedSyncState(Base):
    __tablename__ = "feed_sync_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_applied_revision: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, default="stable")
    frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="audit_logs")

    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    # For MVP, actor is the admin key (hashed). This leaves room for future auth models.
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)  # e.g. "admin_key"
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)  # sha256 hex digest

    action: Mapped[str] = mapped_column(String(128), nullable=False)  # e.g. "device.delete"
    target_type: Mapped[str | None] = mapped_column(String(64), nullable=True)  # e.g. "device"
    target_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )  # typically a UUID string

    request_method: Mapped[str | None] = mapped_column(String(8), nullable=True)
    request_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    remote_addr: Mapped[str | None] = mapped_column(String(64), nullable=True)

    data: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    __table_args__ = (
        Index("ix_audit_logs_tenant_id_ts", "tenant_id", "ts"),
        Index("ix_audit_logs_ts", "ts"),
        Index("ix_audit_logs_action", "action"),
        Index("ix_audit_logs_target", "target_type", "target_id"),
    )


class WebhookEndpoint(Base):
    __tablename__ = "webhook_endpoints"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Encrypted when BASELINER_BULK_SECRET_KEY is configured.
    secret: Mapped[str] = mapped_column(Text, nullable=False)
    secret_is_encrypted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    event_types: Mapped[list[str]] = mapped_column(JSON_COL, nullable=False, default=list)
    headers: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    created_by_actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    deliveries: Mapped[list["WebhookDelivery"]] = relationship(
        back_populates="endpoint", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_webhook_endpoints_tenant_id", "tenant_id"),
        Index("ix_webhook_endpoints_is_enabled", "is_enabled"),
    )


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    endpoint_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("webhook_endpoints.id", ondelete="CASCADE"), nullable=False
    )

    event_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)

    status: Mapped[WebhookDeliveryStatus] = mapped_column(
        Enum(WebhookDeliveryStatus), nullable=False, default=WebhookDeliveryStatus.pending
    )
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_response_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)

    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    endpoint: Mapped["WebhookEndpoint"] = relationship(back_populates="deliveries")

    __table_args__ = (
        UniqueConstraint("endpoint_id", "event_id", name="uq_webhook_deliveries_endpoint_event"),
        Index("ix_webhook_deliveries_endpoint_id", "endpoint_id"),
        Index("ix_webhook_deliveries_event_id", "event_id"),
        Index("ix_webhook_deliveries_status", "status"),
        Index("ix_webhook_deliveries_next_attempt_at", "next_attempt_at"),
    )


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="policies")

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    schema_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0")
    document: Mapped[dict] = mapped_column(JSON_COL, nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    assignments: Mapped[list["PolicyAssignment"]] = relationship(
        back_populates="policy", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_policies_tenant_id_name"),
        Index("ix_policies_tenant_id", "tenant_id"),
        Index("ix_policies_is_active", "is_active"),
    )


class Control(Base):
    __tablename__ = "controls"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    framework: Mapped[str] = mapped_column(String(128), nullable=False)
    control_id: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    severity: Mapped[ControlSeverity] = mapped_column(
        Enum(ControlSeverity), nullable=False, default=ControlSeverity.medium
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    references: Mapped[list] = mapped_column(JSON_COL, nullable=False, default=list)
    tags: Mapped[list] = mapped_column(JSON_COL, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="controls")

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "framework", "control_id", name="uq_controls_tenant_framework_id"
        ),
        Index("ix_controls_tenant_framework_control_id", "tenant_id", "framework", "control_id"),
    )


class PolicyResourceControl(Base):
    __tablename__ = "policy_resource_controls"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    policy_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("policies.id", ondelete="CASCADE"), nullable=False
    )
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(256), nullable=False)
    control_pk: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("controls.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="policy_resource_controls")
    control: Mapped["Control"] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "policy_id",
            "resource_type",
            "resource_id",
            "control_pk",
            name="uq_policy_resource_controls",
        ),
        Index("ix_policy_resource_controls_control_pk", "control_pk"),
        Index(
            "ix_policy_resource_controls_tenant_policy_resource",
            "tenant_id",
            "policy_id",
            "resource_type",
            "resource_id",
        ),
    )


class PolicyDependencyRef(Base):
    __tablename__ = "policy_dependency_refs"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    policy_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("policies.id", ondelete="CASCADE"), nullable=False
    )
    dependency_type: Mapped[str] = mapped_column(String(64), nullable=False)
    dependency_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "policy_id",
            "dependency_type",
            "dependency_id",
            name="uq_policy_dependency_refs",
        ),
        Index(
            "ix_policy_dependency_refs_lookup",
            "tenant_id",
            "dependency_type",
            "dependency_id",
        ),
        Index("ix_policy_dependency_refs_policy_id", "policy_id"),
    )


class PolicyAssignment(Base):
    __tablename__ = "policy_assignments"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="assignments")

    device_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("devices.id", ondelete="CASCADE"), nullable=True
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("device_groups.id", ondelete="CASCADE"), nullable=True
    )
    policy_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("policies.id", ondelete="CASCADE"), nullable=False
    )

    mode: Mapped[AssignmentMode] = mapped_column(
        Enum(AssignmentMode), nullable=False, default=AssignmentMode.enforce
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    device: Mapped["Device | None"] = relationship(back_populates="assignments")
    group: Mapped["DeviceGroup | None"] = relationship(back_populates="assignments")
    policy: Mapped["Policy"] = relationship(back_populates="assignments")

    __table_args__ = (
        Index("ix_policy_assignments_tenant_id", "tenant_id"),
        CheckConstraint(
            "(device_id IS NOT NULL AND group_id IS NULL) OR (device_id IS NULL AND group_id IS NOT NULL)",
            name="ck_policy_assignments_one_target",
        ),
        UniqueConstraint("device_id", "policy_id", name="uq_policy_assignment_device_policy"),
        UniqueConstraint("group_id", "policy_id", name="uq_policy_assignment_group_policy"),
        Index("ix_policy_assignments_device_id", "device_id"),
        Index("ix_policy_assignments_group_id", "group_id"),
        Index("ix_policy_assignments_policy_id", "policy_id"),
    )


class OnboardingPlan(Base):
    __tablename__ = "onboarding_plans"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="audit")
    rollout_strategy: Mapped[str] = mapped_column(String(32), nullable=False, default="canary")
    policy_ids: Mapped[list[str]] = mapped_column(JSON_COL, nullable=False, default=list)
    target_group_ids: Mapped[list[str]] = mapped_column(JSON_COL, nullable=False, default=list)
    canary_group_ids: Mapped[list[str]] = mapped_column(JSON_COL, nullable=False, default=list)
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="onboarding_plans")

    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_onboarding_plans_tenant_name"),
        Index("ix_onboarding_plans_tenant_created", "tenant_id", "created_at"),
    )


class DashboardTriageState(Base):
    __tablename__ = "dashboard_triage_state"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    incident_key: Mapped[str] = mapped_column(String(255), nullable=False)
    incident_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    assignee: Mapped[str | None] = mapped_column(String(255), nullable=True)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    priority_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_action_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_action_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="dashboard_triage_states")

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "incident_key",
            name="uq_dashboard_triage_state_tenant_incident",
        ),
        Index("ix_dashboard_triage_state_tenant_status", "tenant_id", "status"),
        Index("ix_dashboard_triage_state_tenant_assignee", "tenant_id", "assignee"),
    )


class IncidentRecord(Base):
    __tablename__ = "incident_records"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    incident_key: Mapped[str] = mapped_column(String(255), nullable=False)
    incident_type: Mapped[str] = mapped_column(String(64), nullable=False)
    incident_class: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="new")
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="Info")
    priority_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    confidence_score: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    entity_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    evidence_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="incident_records")
    actions: Mapped[list["IncidentAction"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )
    queue_items: Mapped[list["IncidentActionQueue"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "incident_key", name="uq_incident_records_tenant_key"),
        Index("ix_incident_records_tenant_state", "tenant_id", "state"),
        Index("ix_incident_records_tenant_severity", "tenant_id", "severity"),
        Index(
            "ix_incident_records_tenant_priority_last_seen",
            "tenant_id",
            "priority_score",
            "last_seen_at",
        ),
        Index(
            "ix_incident_records_tenant_class_last_seen",
            "tenant_id",
            "incident_class",
            "last_seen_at",
        ),
    )


class IncidentAction(Base):
    __tablename__ = "incident_actions"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    incident_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("incident_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False, default="admin")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    result_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    playbook_run_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("remediation_playbook_runs.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="incident_actions")
    incident: Mapped["IncidentRecord"] = relationship(back_populates="actions")

    __table_args__ = (
        Index(
            "ix_incident_actions_tenant_incident_created", "tenant_id", "incident_id", "created_at"
        ),
        Index(
            "ix_incident_actions_tenant_action_created", "tenant_id", "action_type", "created_at"
        ),
    )


class IncidentActionQueue(Base):
    __tablename__ = "incident_action_queue"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    incident_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(),
        ForeignKey("incident_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    playbook_run_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(),
        ForeignKey("remediation_playbook_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    queue_type: Mapped[str] = mapped_column(String(32), nullable=False, default="human_action")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    assignee: Mapped[str | None] = mapped_column(String(255), nullable=True)
    requested_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="incident_action_queue_items")
    incident: Mapped["IncidentRecord | None"] = relationship(back_populates="queue_items")

    __table_args__ = (
        Index("ix_incident_action_queue_tenant_status", "tenant_id", "status"),
        Index("ix_incident_action_queue_tenant_type_status", "tenant_id", "queue_type", "status"),
        Index(
            "ix_incident_action_queue_tenant_updated",
            "tenant_id",
            "updated_at",
        ),
    )


class AutomationWindow(Base):
    __tablename__ = "automation_windows"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False, default="tenant")
    scope_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mode: Mapped[str] = mapped_column(String(32), nullable=False, default="audit_window")
    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        Index("ix_automation_windows_tenant_scope", "tenant_id", "scope_type", "scope_id"),
        Index(
            "ix_automation_windows_active_time",
            "tenant_id",
            "is_active",
            "starts_at",
            "ends_at",
        ),
    )


class AutomationSchedule(Base):
    __tablename__ = "automation_schedules"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False, default="tenant")
    scope_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    jitter_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    payload_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        Index("ix_automation_schedules_tenant_enabled", "tenant_id", "enabled"),
        Index("ix_automation_schedules_due", "enabled", "next_run_at"),
    )


class UpdateApproval(Base):
    __tablename__ = "update_approvals"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False, default="tenant")
    scope_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="paused")
    sources_json: Mapped[list[str]] = mapped_column(JSON_COL, nullable=False, default=list)
    windows_classifications_json: Mapped[list[str]] = mapped_column(
        JSON_COL, nullable=False, default=list
    )
    reboot_policy: Mapped[str] = mapped_column(String(32), nullable=False, default="defer")
    approval_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "scope_type", "scope_id", name="uq_update_approvals_tenant_scope"
        ),
        Index("ix_update_approvals_tenant_status", "tenant_id", "status"),
    )


class DeviceUpdateOffer(Base):
    __tablename__ = "device_update_offers"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    update_key: Mapped[str] = mapped_column(String(256), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    classification: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kb_ids_json: Mapped[list[str]] = mapped_column(JSON_COL, nullable=False, default=list)
    current_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    available_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reboot_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="available")
    raw: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "device_id",
            "source",
            "update_key",
            name="uq_device_update_offers_tenant_device_source_key",
        ),
        Index("ix_device_update_offers_tenant_device", "tenant_id", "device_id"),
        Index("ix_device_update_offers_tenant_source", "tenant_id", "source"),
        Index("ix_device_update_offers_tenant_status", "tenant_id", "status"),
    )


class RemediationPlaybook(Base):
    __tablename__ = "remediation_playbooks"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(256), nullable=False)
    fix_script_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("script_library_items.id", ondelete="SET NULL"), nullable=True
    )
    fix_params_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "resource_type",
            "resource_id",
            name="uq_remediation_playbooks_tenant_resource",
        ),
        Index("ix_remediation_playbooks_tenant_enabled", "tenant_id", "enabled"),
    )


class RemediationBinding(Base):
    __tablename__ = "remediation_bindings"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    trigger_type: Mapped[str] = mapped_column(String(64), nullable=False)
    trigger_value: Mapped[str] = mapped_column(String(255), nullable=False)
    remediation_playbook_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("remediation_playbooks.id", ondelete="CASCADE"),
        nullable=False,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    conditions_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="remediation_bindings")
    playbook: Mapped["RemediationPlaybook"] = relationship()

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "trigger_type",
            "trigger_value",
            "remediation_playbook_id",
            name="uq_remediation_bindings_tenant_trigger_playbook",
        ),
        Index(
            "ix_remediation_bindings_tenant_trigger",
            "tenant_id",
            "trigger_type",
            "trigger_value",
        ),
        Index("ix_remediation_bindings_tenant_enabled", "tenant_id", "enabled"),
    )


class RemediationPlaybookRun(Base):
    __tablename__ = "remediation_playbook_runs"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    playbook_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("remediation_playbooks.id", ondelete="SET NULL"), nullable=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(256), nullable=False)
    trigger_run_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("runs.id", ondelete="SET NULL"), nullable=True
    )
    trigger_reason: Mapped[str] = mapped_column(
        String(64), nullable=False, default="heuristic_3x_24h"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_run_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("runs.id", ondelete="SET NULL"), nullable=True
    )
    diagnostic_command_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("device_commands.id", ondelete="SET NULL"), nullable=True
    )
    diagnostic_meta_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    terminal_reason: Mapped[str | None] = mapped_column(String(96), nullable=True)
    human_action_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    human_action_hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_transition_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        Index("ix_remediation_playbook_runs_tenant_status", "tenant_id", "status"),
        Index(
            "ix_remediation_playbook_runs_tenant_resource",
            "tenant_id",
            "device_id",
            "resource_type",
            "resource_id",
        ),
        Index("ix_remediation_playbook_runs_trigger_run", "trigger_run_id"),
    )


class RemediationPlaybookStep(Base):
    __tablename__ = "remediation_playbook_steps"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    playbook_run_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("remediation_playbook_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    step_ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    step_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    command_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("device_commands.id", ondelete="SET NULL"), nullable=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("runs.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    error_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        UniqueConstraint(
            "playbook_run_id",
            "step_ordinal",
            name="uq_remediation_playbook_steps_run_ordinal",
        ),
        Index("ix_remediation_playbook_steps_run_status", "playbook_run_id", "status"),
        Index("ix_remediation_playbook_steps_command_id", "command_id"),
    )


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="runs")

    device_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("devices.id", ondelete="CASCADE")
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    effective_policy_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    kind: Mapped[RunKind] = mapped_column(Enum(RunKind), nullable=False, default=RunKind.apply)

    status: Mapped[RunStatus] = mapped_column(
        Enum(RunStatus), nullable=False, default=RunStatus.running
    )

    agent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # Correlation id for tracing agent/server activity (propagated from X-Correlation-ID)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # Snapshot of the effective policy used for this run (compiled/merged)
    policy_snapshot: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    # Summary stats: counts, durations, etc.
    summary: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    device: Mapped["Device"] = relationship(back_populates="runs")
    items: Mapped[list["RunItem"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    logs: Mapped[list["LogEvent"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_runs_tenant_id_started_at", "tenant_id", "started_at"),
        Index("ix_runs_device_id_started_at", "device_id", "started_at"),
        Index("ix_runs_device_id_kind_started_at", "device_id", "kind", "started_at"),
        Index("ix_runs_correlation_id", "correlation_id"),
        UniqueConstraint("device_id", "idempotency_key", name="uq_runs_device_id_idempotency_key"),
    )


class RunItem(Base):
    __tablename__ = "run_items"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="run_items")

    run_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey("runs.id", ondelete="CASCADE"))

    resource_type: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # "winget.package", "script.powershell"
    resource_id: Mapped[str] = mapped_column(
        String(256), nullable=False
    )  # e.g., winget Id or script name/key
    name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    compliant_before: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    compliant_after: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    changed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reboot_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    status_detect: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus), nullable=False, default=StepStatus.not_run
    )
    status_remediate: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus), nullable=False, default=StepStatus.not_run
    )
    status_validate: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus), nullable=False, default=StepStatus.not_run
    )

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    evidence: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    controls_json: Mapped[list] = mapped_column(JSON_COL, nullable=False, default=list)
    error: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    run: Mapped["Run"] = relationship(back_populates="items")
    logs: Mapped[list["LogEvent"]] = relationship(
        back_populates="run_item", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_run_items_tenant_id_run_id", "tenant_id", "run_id"),
        Index("ix_run_items_run_id", "run_id"),
        Index("ix_run_items_run_id_ordinal", "run_id", "ordinal"),
        Index("ix_run_items_resource_type_id", "resource_type", "resource_id"),
        Index("ix_run_items_tenant_resource", "tenant_id", "resource_type", "resource_id"),
    )


class ComplianceException(Base):
    __tablename__ = "compliance_exceptions"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    baseline_pack_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("policies.id", ondelete="CASCADE"), nullable=False
    )
    framework: Mapped[str] = mapped_column(String(128), nullable=False)
    control_id: Mapped[str] = mapped_column(String(128), nullable=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("devices.id", ondelete="CASCADE"), nullable=True
    )
    all_devices: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    resource_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status: Mapped[ComplianceExceptionStatus] = mapped_column(
        Enum(ComplianceExceptionStatus), nullable=False, default=ComplianceExceptionStatus.pending
    )
    waiver_type: Mapped[ComplianceWaiverType] = mapped_column(
        Enum(ComplianceWaiverType), nullable=False, default=ComplianceWaiverType.temporary
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    attachments: Mapped[list] = mapped_column(JSON_COL, nullable=False, default=list)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    tenant: Mapped["Tenant"] = relationship(back_populates="compliance_exceptions")

    __table_args__ = (
        CheckConstraint(
            "(all_devices = true AND device_id IS NULL) OR (all_devices = false)",
            name="ck_compliance_exceptions_scope",
        ),
        Index(
            "ix_compliance_exceptions_lookup",
            "tenant_id",
            "baseline_pack_id",
            "framework",
            "control_id",
            "device_id",
            "status",
            "expires_at",
        ),
    )


class EvidenceExport(Base):
    __tablename__ = "evidence_exports"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    baseline_pack_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("policies.id", ondelete="CASCADE"), nullable=False
    )
    month_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    include_exceptions: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[EvidenceExportStatus] = mapped_column(
        Enum(EvidenceExportStatus), nullable=False, default=EvidenceExportStatus.pending
    )
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    storage_backend: Mapped[str] = mapped_column(String(32), nullable=False, default="filesystem")
    object_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_type: Mapped[str] = mapped_column(
        String(128), nullable=False, default="application/zip"
    )
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    filters_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    tenant: Mapped["Tenant"] = relationship(back_populates="evidence_exports")

    __table_args__ = (
        Index("ix_evidence_exports_lookup", "tenant_id", "baseline_pack_id", "month_start"),
    )


class ProofRecord(Base):
    __tablename__ = "proof_records"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    source_run_item_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    device_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    device_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    hostname: Mapped[str | None] = mapped_column(String(255), nullable=True)
    baseline_pack_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    baseline_pack_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    policy_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    policy_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    framework: Mapped[str] = mapped_column(String(128), nullable=False)
    control_id: Mapped[str] = mapped_column(String(128), nullable=False)
    control_title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    severity: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[ProofRecordStatus] = mapped_column(Enum(ProofRecordStatus), nullable=False)
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_run_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    source_run_ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    pre_state_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    post_state_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    remediation_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    validation_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    source_evidence_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    links_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="proof_records")

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "source_run_item_id",
            "framework",
            "control_id",
            name="uq_proof_records_source_control",
        ),
        Index("ix_proof_records_lookup", "tenant_id", "baseline_pack_id", "event_at"),
        Index("ix_proof_records_device", "tenant_id", "device_id", "event_at"),
        Index("ix_proof_records_control", "tenant_id", "framework", "control_id", "event_at"),
    )


class ExposureWindow(Base):
    __tablename__ = "exposure_windows"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    device_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    hostname: Mapped[str | None] = mapped_column(String(255), nullable=True)
    baseline_pack_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    baseline_pack_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    framework: Mapped[str] = mapped_column(String(128), nullable=False)
    control_id: Mapped[str] = mapped_column(String(128), nullable=False)
    control_title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    severity: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[ExposureWindowStatus] = mapped_column(
        Enum(ExposureWindowStatus), nullable=False, default=ExposureWindowStatus.open
    )
    first_noncompliant_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_noncompliant_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    remediated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    exposure_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latest_proof_record_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    latest_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="exposure_windows")

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "device_id",
            "baseline_pack_id",
            "framework",
            "control_id",
            "resource_type",
            "resource_id",
            "first_noncompliant_at",
            name="uq_exposure_windows_scope_started_at",
        ),
        Index("ix_exposure_windows_lookup", "tenant_id", "baseline_pack_id", "status"),
        Index("ix_exposure_windows_device", "tenant_id", "device_id", "status"),
        Index("ix_exposure_windows_control", "tenant_id", "framework", "control_id", "status"),
    )


class ReportPreset(Base):
    __tablename__ = "report_presets"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    report_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    filters_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="report_presets")

    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_report_presets_tenant_name"),
        Index("ix_report_presets_tenant_slug", "tenant_id", "report_slug"),
        Index("ix_report_presets_tenant_default", "tenant_id", "is_default"),
    )


class ReportCacheEntry(Base):
    __tablename__ = "report_cache_entries"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    report_family: Mapped[str] = mapped_column(String(64), nullable=False)
    report_key: Mapped[str] = mapped_column(String(255), nullable=False)
    filters_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    payload_json: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    data_as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="report_cache_entries")

    __table_args__ = (
        UniqueConstraint("tenant_id", "report_key", name="uq_report_cache_entries_tenant_key"),
        Index("ix_report_cache_entries_tenant_family", "tenant_id", "report_family"),
        Index("ix_report_cache_entries_tenant_expires", "tenant_id", "expires_at"),
    )


class ComplianceJob(Base):
    __tablename__ = "compliance_jobs"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )
    job_type: Mapped[ComplianceJobType] = mapped_column(
        Enum(ComplianceJobType), nullable=False, default=ComplianceJobType.snapshot
    )
    status: Mapped[ComplianceJobStatus] = mapped_column(
        Enum(ComplianceJobStatus), nullable=False, default=ComplianceJobStatus.pending
    )
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    request_payload: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    result_payload: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    tenant: Mapped["Tenant"] = relationship(back_populates="compliance_jobs")

    __table_args__ = (
        Index("ix_compliance_jobs_tenant_created", "tenant_id", "created_at"),
        Index("ix_compliance_jobs_tenant_status", "tenant_id", "status"),
        Index("ix_compliance_jobs_tenant_type_status", "tenant_id", "job_type", "status"),
    )


class LogEvent(Base):
    __tablename__ = "log_events"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        GUID(),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
    )

    tenant: Mapped["Tenant"] = relationship(back_populates="log_events")

    run_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey("runs.id", ondelete="CASCADE"))
    run_item_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("run_items.id", ondelete="CASCADE"), nullable=True
    )

    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    level: Mapped[LogLevel] = mapped_column(Enum(LogLevel), nullable=False, default=LogLevel.info)

    message: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict] = mapped_column(JSON_COL, nullable=False, default=dict)

    run: Mapped["Run"] = relationship(back_populates="logs")
    run_item: Mapped["RunItem"] = relationship(back_populates="logs")

    __table_args__ = (
        Index("ix_log_events_tenant_id_run_id_ts", "tenant_id", "run_id", "ts"),
        Index("ix_log_events_run_id_ts", "run_id", "ts"),
        Index("ix_log_events_run_item_id", "run_item_id"),
    )


# Backwards-compatible alias: older code/tests referred to group assignments separately.
# Group assignments are represented by PolicyAssignment rows with group_id set.
PolicyGroupAssignment = PolicyAssignment
