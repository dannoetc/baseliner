from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import JSON, Boolean, String, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class CPInstance(Base):
    __tablename__ = "cp_instances"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    customer: Mapped[str] = mapped_column(String(256), nullable=False)
    environment: Mapped[str] = mapped_column(String(64), nullable=False)
    region: Mapped[str] = mapped_column(String(64), nullable=False)
    health: Mapped[str] = mapped_column(String(32), nullable=False)
    last_heartbeat: Mapped[str] = mapped_column(String(64), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    last_revision: Mapped[str] = mapped_column(String(128), nullable=False)
    sync_status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tenant_url: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    metrics_json: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False)
    recent_events_json: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False)
    feed_status_json: Mapped[dict[str, str | None]] = mapped_column(JSON, nullable=False)
    labels_json: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)


class CPOrg(Base):
    __tablename__ = "cp_orgs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False, unique=True)
    org_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class CPOrgMembership(Base):
    __tablename__ = "cp_org_memberships"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    org_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_email: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class CPEntitlement(Base):
    __tablename__ = "cp_entitlements"

    org_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    max_instances: Mapped[int] = mapped_column(nullable=False, default=1)
    max_managed_customers: Mapped[int] = mapped_column(nullable=False, default=0)
    allow_instance_provisioning: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    allow_compliance_reporting: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    allow_shared_instance_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allow_advanced_support_controls: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class CPInstanceAccess(Base):
    __tablename__ = "cp_instance_access"

    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_customer_org_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    managed_by_partner_org_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class CPSupportGrant(Base):
    __tablename__ = "cp_support_grants"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_org_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    instance_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True, default="pending")
    requested_by: Mapped[str] = mapped_column(String(256), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(256), nullable=True)
    capabilities_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    reason: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    ticket_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    starts_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expires_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class CPLibraryItem(Base):
    __tablename__ = "cp_library_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    support_tier: Mapped[str] = mapped_column(String(32), nullable=False)
    deprecated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    latest_version: Mapped[str] = mapped_column(String(64), nullable=False)
    versions_json: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)


class CPLibrarySoftwareValidation(Base):
    __tablename__ = "cp_library_software_validations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    software_item_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    software_version_id: Mapped[str] = mapped_column(
        String(128), nullable=False, unique=True, index=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True, default="pending")
    validation_profile: Mapped[str | None] = mapped_column(String(128), nullable=True)
    decision_summary: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(256), nullable=True)
    decided_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class CPLibrarySoftwareValidationEvidence(Base):
    __tablename__ = "cp_library_software_validation_evidence"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    validation_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    signal_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    signal_value_json: Mapped[dict[str, object] | str | int | float | bool | None] = mapped_column(
        JSON, nullable=True
    )
    signal_level: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    collected_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class CPLibrarySoftwareValidationHistory(Base):
    __tablename__ = "cp_library_software_validation_history"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    validation_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    actor: Mapped[str] = mapped_column(String(256), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class CPFeedRevision(Base):
    __tablename__ = "cp_feed_revisions"

    revision: Mapped[str] = mapped_column(String(128), primary_key=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    published_at: Mapped[str] = mapped_column(String(64), nullable=False)
    notes: Mapped[str] = mapped_column(String(2048), nullable=False)
    scripts_count: Mapped[int] = mapped_column(nullable=False)
    software_count: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    signature: Mapped[str] = mapped_column(String(256), nullable=False)
    download_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    scripts_json: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    software_json: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)


class CPAuditEvent(Base):
    __tablename__ = "cp_audit_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    actor: Mapped[str] = mapped_column(String(256), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    instance_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    instance_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metadata_json: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)


class CPUser(Base):
    __tablename__ = "cp_users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    email: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    last_active: Mapped[str] = mapped_column(String(64), nullable=False)


class CPApiToken(Base):
    __tablename__ = "cp_api_tokens"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class CPActivity(Base):
    __tablename__ = "cp_activity"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(String(512), nullable=False)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    instance_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    revision: Mapped[str | None] = mapped_column(String(128), nullable=True)
    channel: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)


class CPNode(Base):
    __tablename__ = "cp_nodes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    address: Mapped[str] = mapped_column(String(256), nullable=False, unique=True)
    region: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    max_instances: Mapped[int] = mapped_column(nullable=False, default=50)
    current_instances: Mapped[int] = mapped_column(nullable=False, default=0)
    last_heartbeat: Mapped[str] = mapped_column(String(64), nullable=False)
    labels_json: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)


class CPNodeEvent(Base):
    __tablename__ = "cp_node_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    node_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(512), nullable=True)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)


class CPNodeOnboardingToken(Base):
    __tablename__ = "cp_node_onboarding_tokens"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    used_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)


class CPInstancePlacement(Base):
    __tablename__ = "cp_instance_placements"

    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    node_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    assigned_at: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="assigned")


class CPInstanceDatabase(Base):
    __tablename__ = "cp_instance_databases"

    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    database_name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    database_user: Mapped[str] = mapped_column(String(128), nullable=False)
    database_host: Mapped[str] = mapped_column(String(256), nullable=False)
    database_port: Mapped[int | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    last_checked_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(nullable=True)
    num_backends: Mapped[int | None] = mapped_column(nullable=True)
    xact_commit: Mapped[int | None] = mapped_column(nullable=True)
    xact_rollback: Mapped[int | None] = mapped_column(nullable=True)
    blks_read: Mapped[int | None] = mapped_column(nullable=True)
    blks_hit: Mapped[int | None] = mapped_column(nullable=True)
    deadlocks: Mapped[int | None] = mapped_column(nullable=True)
    stats_reset: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CPNodeCapacitySnapshot(Base):
    __tablename__ = "cp_node_capacity_snapshots"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    node_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    cpu_allocatable_millicores: Mapped[int] = mapped_column(nullable=False)
    cpu_used_millicores: Mapped[int] = mapped_column(nullable=False)
    memory_allocatable_mb: Mapped[int] = mapped_column(nullable=False)
    memory_used_mb: Mapped[int] = mapped_column(nullable=False)
    disk_allocatable_gb: Mapped[int] = mapped_column(nullable=False)
    disk_used_gb: Mapped[int] = mapped_column(nullable=False)
    instance_count: Mapped[int] = mapped_column(nullable=False)


class CPProvisioningJob(Base):
    __tablename__ = "cp_provisioning_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    node_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    instance_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tenant_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    request_json: Mapped[dict[str, str | bool | None]] = mapped_column(JSON, nullable=False)
    logs_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    error: Mapped[str | None] = mapped_column(String(2048), nullable=True)


class CPProvisioningJobStep(Base):
    __tablename__ = "cp_provisioning_job_steps"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    ordinal: Mapped[int] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(String(2048), nullable=False)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False)


class CPIntegrationConnection(Base):
    __tablename__ = "cp_integration_connections"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    last_success_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    config_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    capabilities_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)


class CPIntegrationSecret(Base):
    __tablename__ = "cp_integration_secrets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    connection_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    secret_kind: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    secret_locator: Mapped[str] = mapped_column(String(4096), nullable=False)
    rotated_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class CPIntegrationSyncRun(Base):
    __tablename__ = "cp_integration_sync_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    connection_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    sync_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    trigger: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    started_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    finished_at: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    stats_json: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False, default=dict)
    error_summary: Mapped[str | None] = mapped_column(String(2048), nullable=True)


class CPExternalAssetLink(Base):
    __tablename__ = "cp_external_asset_links"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


class CPExternalFinding(Base):
    __tablename__ = "cp_external_findings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    asset_ref: Mapped[str | None] = mapped_column(String(256), nullable=True, index=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str | None] = mapped_column(String(4096), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    first_seen_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    last_seen_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    raw_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)


class CPRolloutConfig(Base):
    __tablename__ = "cp_rollout_config"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    stable_api_image: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    stable_ui_image: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    beta_api_image: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    beta_ui_image: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class ControlPlaneDatabase:
    def __init__(self, database_url: str) -> None:
        connect_args: dict[str, object] = {}
        if database_url.startswith("sqlite:"):
            # TestClient and worker threads access the same DB handle in tests/dev.
            connect_args["check_same_thread"] = False
        self.engine = create_engine(database_url, pool_pre_ping=True, connect_args=connect_args)
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

    def create_schema(self) -> None:
        Base.metadata.create_all(self.engine)
        self._ensure_backfill_columns()

    def _ensure_backfill_columns(self) -> None:
        inspector = inspect(self.engine)
        table_names = set(inspector.get_table_names())
        dialect = self.engine.dialect.name
        with self.engine.connect() as connection:
            if "cp_instances" in table_names:
                instance_column_names = {
                    col["name"] for col in inspector.get_columns("cp_instances")
                }
                if "labels_json" not in instance_column_names:
                    if dialect == "postgresql":
                        connection.execute(
                            text(
                                "ALTER TABLE cp_instances "
                                "ADD COLUMN IF NOT EXISTS labels_json JSON NOT NULL DEFAULT '{}'::json"
                            )
                        )
                    else:
                        connection.execute(
                            text(
                                "ALTER TABLE cp_instances "
                                "ADD COLUMN labels_json JSON NOT NULL DEFAULT '{}'"
                            )
                        )
                    connection.commit()
        if "cp_provisioning_jobs" not in table_names:
            return
        column_names = {col["name"] for col in inspector.get_columns("cp_provisioning_jobs")}
        with self.engine.connect() as connection:
            if "request_json" not in column_names:
                if dialect == "postgresql":
                    connection.execute(
                        text(
                            "ALTER TABLE cp_provisioning_jobs "
                            "ADD COLUMN IF NOT EXISTS request_json JSON NOT NULL DEFAULT '{}'::json"
                        )
                    )
                else:
                    # sqlite and others
                    connection.execute(
                        text(
                            "ALTER TABLE cp_provisioning_jobs "
                            "ADD COLUMN request_json JSON NOT NULL DEFAULT '{}'"
                        )
                    )
            if "idempotency_key" not in column_names:
                if dialect == "postgresql":
                    connection.execute(
                        text(
                            "ALTER TABLE cp_provisioning_jobs "
                            "ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(128)"
                        )
                    )
                else:
                    connection.execute(
                        text(
                            "ALTER TABLE cp_provisioning_jobs "
                            "ADD COLUMN idempotency_key VARCHAR(128)"
                        )
                    )
            if "cancel_requested" not in column_names:
                if dialect == "postgresql":
                    connection.execute(
                        text(
                            "ALTER TABLE cp_provisioning_jobs "
                            "ADD COLUMN IF NOT EXISTS cancel_requested BOOLEAN NOT NULL DEFAULT FALSE"
                        )
                    )
                else:
                    connection.execute(
                        text(
                            "ALTER TABLE cp_provisioning_jobs "
                            "ADD COLUMN cancel_requested BOOLEAN NOT NULL DEFAULT 0"
                        )
                    )
            connection.commit()

    def clear_control_plane_data(self) -> None:
        inspector = inspect(self.engine)
        table_names = [name for name in inspector.get_table_names() if name.startswith("cp_")]
        if not table_names:
            return
        with self.engine.begin() as connection:
            for table_name in table_names:
                connection.execute(text(f"DELETE FROM {table_name}"))

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def ping(self) -> bool:
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return True
        except Exception:
            return False
