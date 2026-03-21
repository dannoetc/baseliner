from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

HealthStatus = Literal["healthy", "degraded", "offline"]
SyncStatus = Literal["synced", "pending", "failed", "frozen", "running", "succeeded"]
FeedChannel = Literal["stable", "beta"]
SupportTier = Literal["supported", "community", "local"]
SoftwareValidationStatus = Literal["pending", "in_testing", "validated", "rejected", "revoked"]
SoftwareValidationSignalLevel = Literal["info", "warn", "fail"]


class DashboardMetrics(BaseModel):
    totalInstances: int
    healthyInstances: int
    offlineInstances: int
    outOfDateFeed: int
    syncFailures24h: int


class AlertItem(BaseModel):
    id: str
    severity: Literal["info", "warning", "critical"]
    message: str
    instanceId: str | None = None


class ActivityItem(BaseModel):
    id: str
    type: Literal[
        "feed_publish",
        "instance_sync",
        "environment_sync",
        "instance_freeze",
        "instance_unfreeze",
    ]
    message: str
    timestamp: str
    instanceId: str | None = None
    revision: str | None = None
    channel: FeedChannel | None = None


class InstanceSummary(BaseModel):
    id: str
    slug: str
    customer: str
    environment: str
    region: str
    health: HealthStatus
    lastHeartbeat: str
    channel: FeedChannel
    lastRevision: str
    syncStatus: SyncStatus
    frozen: bool
    tenantUrl: str
    labels: dict[str, str] = Field(default_factory=dict)
    lastSyncAt: str | None = None
    keycloakEnabled: bool = False
    databaseStatus: Literal["healthy", "degraded", "offline", "unknown"] = "unknown"


class InstanceEvent(BaseModel):
    id: str
    message: str
    timestamp: str
    type: Literal["sync", "freeze", "alert", "heartbeat", "recovery"]


class InstanceMetrics(BaseModel):
    devices: int
    policies: int
    runs24h: int
    failures24h: int


class InstanceFeedStatus(BaseModel):
    lastCheckedAt: str
    lastAppliedRevision: str
    lastError: str | None = None


class InstanceDetail(InstanceSummary):
    metrics: InstanceMetrics
    recentEvents: list[InstanceEvent]
    feedStatus: InstanceFeedStatus


class InstanceDatabaseStats(BaseModel):
    instanceId: str
    slug: str
    databaseName: str
    databaseUser: str
    databaseHost: str
    databasePort: int | None = None
    status: Literal["healthy", "degraded", "offline", "unknown"]
    lastCheckedAt: str | None = None
    lastError: str | None = None
    sizeBytes: int | None = None
    numBackends: int | None = None
    xactCommit: int | None = None
    xactRollback: int | None = None
    blksRead: int | None = None
    blksHit: int | None = None
    deadlocks: int | None = None
    statsReset: str | None = None
    cacheHitRatio: float | None = None


class DatabaseOverview(BaseModel):
    totalDatabases: int
    healthyDatabases: int
    degradedDatabases: int
    offlineDatabases: int
    unknownDatabases: int
    totalSizeBytes: int
    checkedAt: str


class LibraryVersion(BaseModel):
    id: str
    version: str
    createdAt: str
    status: Literal["published", "draft", "deprecated"]
    sha256: str
    notes: str | None = None
    content: str | None = None
    language: str | None = None
    sourceType: str | None = None
    wingetId: str | None = None
    wingetSource: str | None = None
    wingetVersion: str | None = None
    preInstallScriptId: str | None = None
    postInstallScriptId: str | None = None
    uninstallScriptId: str | None = None
    detectScript: str | None = None
    installScript: str | None = None
    uninstallScript: str | None = None
    installTimeoutSeconds: int | None = None
    allowUpgrade: bool | None = None
    definitionJson: dict[str, object] | None = None
    validationStatus: SoftwareValidationStatus | None = None
    validationProfile: str | None = None
    validatedAt: str | None = None
    validatedBy: str | None = None
    validationSummary: str | None = None


class LibraryItem(BaseModel):
    id: str
    name: str
    type: Literal["software", "script"]
    supportTier: SupportTier
    deprecated: bool
    latestVersion: str
    versions: list[LibraryVersion]
    description: str | None = None
    tags: list[str] = Field(default_factory=list)
    latestStatus: Literal["published", "draft", "deprecated"] | None = None
    latestSha256: str | None = None


class SoftwareValidationEvidence(BaseModel):
    id: str
    signalKey: str
    signalValue: dict[str, object] | str | int | float | bool | None
    signalLevel: SoftwareValidationSignalLevel
    source: Literal["manual", "agent", "ci"]
    collectedAt: str


class SoftwareValidationHistory(BaseModel):
    id: str
    fromStatus: SoftwareValidationStatus | None = None
    toStatus: SoftwareValidationStatus
    reason: str | None = None
    actor: str
    correlationId: str | None = None
    createdAt: str


class SoftwareValidationRecord(BaseModel):
    id: str
    itemId: str
    version: str
    versionId: str
    status: SoftwareValidationStatus
    validationProfile: str | None = None
    decisionSummary: str | None = None
    decidedBy: str | None = None
    decidedAt: str | None = None
    createdAt: str
    updatedAt: str
    failureSummary: str | None = None
    latestFailSignal: dict[str, object | str | int | float | bool | None] | None = None
    evidence: list[SoftwareValidationEvidence] = Field(default_factory=list)
    history: list[SoftwareValidationHistory] = Field(default_factory=list)


class SoftwareValidationQueueItem(BaseModel):
    itemId: str
    itemName: str
    version: str
    versionId: str
    sourceType: str | None = None
    supportTier: SupportTier
    status: SoftwareValidationStatus
    latestEvidenceAt: str | None = None
    decidedAt: str | None = None
    decidedBy: str | None = None
    summary: str | None = None
    failureSummary: str | None = None
    failSignalCount: int = 0


class CreateLibraryItemPayload(BaseModel):
    name: str = Field(min_length=2, max_length=256)
    supportTier: SupportTier = "supported"
    description: str | None = Field(default=None, max_length=2048)
    deprecated: bool = False
    tags: list[str] = Field(default_factory=list, max_length=32)
    version: str = Field(min_length=1, max_length=128)
    status: Literal["published", "draft", "deprecated"] = "published"
    sha256: str | None = Field(default=None, min_length=8, max_length=256)
    notes: str | None = Field(default=None, max_length=2048)
    content: str | None = Field(default=None, max_length=200000)
    language: str | None = Field(default=None, max_length=64)
    sourceType: str | None = Field(default=None, max_length=64)
    wingetId: str | None = Field(default=None, max_length=255)
    wingetSource: str | None = Field(default=None, max_length=128)
    wingetVersion: str | None = Field(default=None, max_length=128)
    preInstallScriptId: str | None = Field(default=None, max_length=128)
    postInstallScriptId: str | None = Field(default=None, max_length=128)
    uninstallScriptId: str | None = Field(default=None, max_length=128)
    detectScript: str | None = Field(default=None, max_length=200000)
    installScript: str | None = Field(default=None, max_length=200000)
    uninstallScript: str | None = Field(default=None, max_length=200000)
    installTimeoutSeconds: int | None = Field(default=None, ge=1, le=86400)
    allowUpgrade: bool | None = None
    definitionJson: dict[str, object] | None = None


class UpdateLibraryItemPayload(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=256)
    supportTier: SupportTier | None = None
    description: str | None = Field(default=None, max_length=2048)
    deprecated: bool | None = None
    tags: list[str] | None = Field(default=None, max_length=32)


class CreateLibraryVersionPayload(BaseModel):
    version: str = Field(min_length=1, max_length=128)
    status: Literal["published", "draft", "deprecated"] = "draft"
    sha256: str | None = Field(default=None, min_length=8, max_length=256)
    notes: str | None = Field(default=None, max_length=2048)
    content: str | None = Field(default=None, max_length=200000)
    language: str | None = Field(default=None, max_length=64)
    sourceType: str | None = Field(default=None, max_length=64)
    wingetId: str | None = Field(default=None, max_length=255)
    wingetSource: str | None = Field(default=None, max_length=128)
    wingetVersion: str | None = Field(default=None, max_length=128)
    preInstallScriptId: str | None = Field(default=None, max_length=128)
    postInstallScriptId: str | None = Field(default=None, max_length=128)
    uninstallScriptId: str | None = Field(default=None, max_length=128)
    detectScript: str | None = Field(default=None, max_length=200000)
    installScript: str | None = Field(default=None, max_length=200000)
    uninstallScript: str | None = Field(default=None, max_length=200000)
    installTimeoutSeconds: int | None = Field(default=None, ge=1, le=86400)
    allowUpgrade: bool | None = None
    definitionJson: dict[str, object] | None = None


class UpdateSoftwareValidationPayload(BaseModel):
    status: SoftwareValidationStatus
    validationProfile: str | None = Field(default=None, max_length=128)
    decisionSummary: str | None = Field(default=None, max_length=2048)
    reason: str | None = Field(default=None, max_length=2048)
    correlationId: str | None = Field(default=None, max_length=128)


class AddSoftwareValidationEvidencePayload(BaseModel):
    signalKey: str = Field(min_length=1, max_length=128)
    signalValue: dict[str, object] | str | int | float | bool | None = None
    signalLevel: SoftwareValidationSignalLevel = "info"
    source: Literal["manual", "agent", "ci"] = "manual"
    collectedAt: str | None = None


class SetLibraryLatestPayload(BaseModel):
    version: str = Field(min_length=1, max_length=128)


class LibraryImpactRevision(BaseModel):
    revision: str
    channel: FeedChannel
    status: Literal["draft", "published"]
    publishedAt: str


class LibraryImpactSummary(BaseModel):
    itemId: str
    itemType: Literal["software", "script"]
    referenceCount: int
    revisions: list[LibraryImpactRevision] = Field(default_factory=list)


class ScriptValidationPayload(BaseModel):
    content: str = Field(min_length=1, max_length=200000)


class ScriptValidationResult(BaseModel):
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    sha256: str


class FeedRevision(BaseModel):
    revision: str
    channel: FeedChannel
    publishedAt: str
    notes: str
    scriptsCount: int
    softwareCount: int
    status: Literal["draft", "published"]


class FeedRevisionDetail(FeedRevision):
    signature: str
    scripts: list[LibraryItem]
    software: list[LibraryItem]
    downloadUrl: str | None = None


class PublishGuardrailIssue(BaseModel):
    itemType: Literal["software", "script"]
    itemId: str
    name: str
    severity: Literal["warning", "error"]
    reason: str


class PublishRevisionPreflight(BaseModel):
    revision: str
    channel: FeedChannel
    blocked: bool
    issues: list[PublishGuardrailIssue] = Field(default_factory=list)
    blockedUnvalidatedCount: int = 0


class AuditEntry(BaseModel):
    id: str
    actor: str
    action: str
    instanceId: str | None = None
    instanceName: str | None = None
    timestamp: str
    metadata: dict[str, str] | None = None


class UserAccount(BaseModel):
    id: str
    name: str
    email: str
    role: Literal["Superadmin", "Operator", "Viewer"]
    lastActive: str
    authProvider: str | None = None
    orgId: str | None = None
    orgType: str | None = None


class SettingsInfo(BaseModel):
    appName: str
    feedPublicKey: str
    environment: str
    region: str
    controlPlaneVersion: str
    oidcEnabled: bool | None = None
    oidcIssuer: str | None = None
    oidcClientId: str | None = None


class AuthLoginPayload(BaseModel):
    password: str = Field(min_length=1, max_length=512)


class AuthStatus(BaseModel):
    authenticated: bool
    expiresAt: str | None = None
    actor: str | None = None
    displayName: str | None = None
    email: str | None = None
    role: str | None = None
    orgId: str | None = None
    orgType: str | None = None


class RolloutImages(BaseModel):
    apiImage: str
    uiImage: str


class RolloutConfig(BaseModel):
    stable: RolloutImages
    beta: RolloutImages
    updatedAt: str


class RolloutConfigUpdatePayload(BaseModel):
    stable: RolloutImages
    beta: RolloutImages


class PaginatedInstances(BaseModel):
    items: list[InstanceSummary]
    total: int


class PaginatedAudit(BaseModel):
    items: list[AuditEntry]
    total: int


class SyncRequest(BaseModel):
    reason: str = Field(min_length=1)
    force: bool = False
    idempotencyKey: str | None = Field(default=None, min_length=1, max_length=128)


class EnvironmentSyncRequest(BaseModel):
    environment: Literal["dev", "prod"]
    reason: str = Field(min_length=1, max_length=512)
    force: bool = False
    includeFrozen: bool = False
    includeInstanceIds: list[str] = Field(default_factory=list, max_length=500)
    excludeInstanceIds: list[str] = Field(default_factory=list, max_length=500)
    idempotencyKey: str | None = Field(default=None, min_length=1, max_length=128)


class EnvironmentSyncResult(BaseModel):
    environment: Literal["dev", "prod"]
    targeted: int
    updated: int
    skippedFrozen: int
    skippedExcluded: int
    failed: int = 0
    deduplicated: bool = False
    updatedInstanceIds: list[str] = Field(default_factory=list)
    targetedInstanceIds: list[str] = Field(default_factory=list)
    skippedFrozenInstanceIds: list[str] = Field(default_factory=list)
    skippedExcludedInstanceIds: list[str] = Field(default_factory=list)
    failedInstanceIds: list[str] = Field(default_factory=list)
    failureReasons: dict[str, str] = Field(default_factory=dict)


class FreezeRequest(BaseModel):
    frozen: bool
    reason: str = Field(min_length=1)
    idempotencyKey: str | None = Field(default=None, min_length=1, max_length=128)


class DeleteInstancePayload(BaseModel):
    reason: str = Field(min_length=1, max_length=512)
    keepData: bool = False
    keepDatabase: bool = False
    keepDns: bool = False


class DeleteInstanceResult(BaseModel):
    status: Literal["deleted"]
    instanceId: str
    slug: str
    logs: list[str] = Field(default_factory=list)


class UpdateInstanceMetadataPayload(BaseModel):
    reason: str = Field(min_length=1, max_length=512)
    environment: Literal["dev", "prod"] | None = None
    labels: dict[str, str] | None = None


class InstanceComplianceReportExportPayload(BaseModel):
    baselinePackId: str = Field(min_length=1, max_length=128)
    windowDays: int = Field(default=30, ge=1, le=365)
    framework: str | None = Field(default=None, max_length=128)
    severity: str | None = Field(default=None, max_length=32)
    includeExceptions: bool = True


class EnableInstanceKeycloakPayload(BaseModel):
    reason: str = Field(min_length=1, max_length=512)
    force: bool = False
    issuerUrl: str | None = Field(default=None, min_length=8, max_length=512)
    clientId: str | None = Field(default=None, min_length=2, max_length=256)
    clientSecret: str | None = Field(default=None, min_length=1, max_length=512)
    scopes: str | None = Field(default=None, min_length=1, max_length=512)
    emailClaim: str | None = Field(default=None, min_length=1, max_length=128)
    nameClaim: str | None = Field(default=None, min_length=1, max_length=128)
    groupsClaim: str | None = Field(default=None, min_length=1, max_length=128)
    allowedDomains: list[str] | None = None
    requiredGroups: list[str] | None = None
    roleMappings: dict[str, str] | None = None
    exportAdminKey: bool = False


class EnableInstanceKeycloakResult(BaseModel):
    instanceId: str
    slug: str
    environment: str
    tenantApiUrl: str
    tenantId: str
    oidcEnabled: bool
    adminKeyExported: bool = False
    adminKey: str | None = None
    message: str


class CreateRevisionPayload(BaseModel):
    channel: FeedChannel
    notes: str
    scripts: list[dict[str, str]]
    software: list[dict[str, str]]


class RevisionCreated(BaseModel):
    revision: str


class PublishRevisionPayload(BaseModel):
    force: bool = False
    reason: str | None = Field(default=None, min_length=1, max_length=512)


class ReleaseRevisionPayload(BaseModel):
    force: bool = False
    reason: str | None = Field(default=None, min_length=1, max_length=512)
    environment: Literal["dev", "prod"] = "prod"
    includeFrozen: bool = False


class FeedRevisionVerifyResult(BaseModel):
    revision: str
    channel: FeedChannel
    verified: bool
    latestRevision: str | None = None
    latestPublishedAt: str | None = None
    sha256: str | None = None
    reason: str | None = None


class FeedReleaseStage(BaseModel):
    key: Literal["preflight", "publish", "pointer_verify", "rollout"]
    label: str
    status: Literal["pending", "running", "passed", "warning", "failed"]
    message: str | None = None


class FeedReleaseRolloutSummary(BaseModel):
    environment: Literal["dev", "prod"]
    total: int
    onRevision: int
    outOfDate: int
    failed: int
    pending: int
    frozen: int
    sampledAt: str
    failureBuckets: list[dict[str, str | int]] = Field(default_factory=list)


class FeedReleaseStatus(BaseModel):
    revision: str
    channel: FeedChannel
    status: Literal["not_released", "failed", "released"]
    message: str | None = None
    stages: list[FeedReleaseStage] = Field(default_factory=list)
    verify: FeedRevisionVerifyResult
    rollout: FeedReleaseRolloutSummary


class InviteUserPayload(BaseModel):
    name: str = Field(min_length=1)
    email: str = Field(min_length=3)
    role: Literal["Superadmin", "Operator", "Viewer"]


class UpdateRolePayload(BaseModel):
    role: Literal["Superadmin", "Operator", "Viewer"]


class EntitlementsPayload(BaseModel):
    maxInstances: int | None = Field(default=None, ge=0)
    maxManagedCustomers: int | None = Field(default=None, ge=0)
    allowInstanceProvisioning: bool | None = None
    allowComplianceReporting: bool | None = None
    allowSharedInstanceMode: bool | None = None
    allowAdvancedSupportControls: bool | None = None


class SupportGrantCreatePayload(BaseModel):
    instanceId: str = Field(min_length=1, max_length=64)
    capabilities: list[str] = Field(default_factory=list, max_length=32)
    startsAt: str = Field(min_length=8, max_length=64)
    expiresAt: str = Field(min_length=8, max_length=64)
    reason: str | None = Field(default=None, max_length=1024)
    ticketRef: str | None = Field(default=None, max_length=128)


class SupportGrantDecisionPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=1024)


class ApiTokenInfo(BaseModel):
    id: str
    label: str
    createdAt: str


NodeStatus = Literal["active", "draining", "offline", "decommissioned"]
ProvisioningStatus = Literal["pending", "running", "failed", "succeeded"]


class NodeSummary(BaseModel):
    id: str
    name: str
    address: str
    region: str
    status: NodeStatus
    maxInstances: int
    currentInstances: int
    lastHeartbeat: str
    latestCapacity: "NodeCapacitySnapshot | None" = None


class NodeDetail(NodeSummary):
    labels: dict[str, str] = Field(default_factory=dict)
    capacitySnapshots: list["NodeCapacitySnapshot"] = Field(default_factory=list)


class RegisterNodePayload(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    address: str = Field(min_length=3, max_length=256)
    region: str = Field(min_length=2, max_length=64)
    maxInstances: int = Field(default=50, ge=1, le=5000)
    labels: dict[str, str] = Field(default_factory=dict)


class CreateNodeOnboardingTokenPayload(BaseModel):
    region: str = Field(min_length=2, max_length=64)
    maxInstances: int = Field(default=50, ge=1, le=5000)
    labels: dict[str, str] = Field(default_factory=dict)
    ttlSeconds: int = Field(default=900, ge=60, le=86400)
    bootstrapNodeName: str | None = Field(default=None, min_length=2, max_length=128)
    k3sUrl: str | None = Field(default=None, min_length=8, max_length=256)
    k3sToken: str | None = Field(default=None, min_length=8, max_length=512)
    k3sNodeName: str | None = Field(default=None, min_length=2, max_length=128)

    @model_validator(mode="after")
    def validate_k3s_join(self) -> "CreateNodeOnboardingTokenPayload":
        if bool(self.k3sUrl) != bool(self.k3sToken):
            raise ValueError("k3sUrl and k3sToken must be provided together")
        return self


class NodeOnboardingTokenResponse(BaseModel):
    token: str
    expiresAt: str
    bootstrapScript: str


class NodeOnboardingTokenSummary(BaseModel):
    id: str
    createdAt: str
    expiresAt: str
    usedAt: str | None = None
    status: Literal["active", "used", "expired", "revoked"]
    region: str
    maxInstances: int
    labels: dict[str, str] = Field(default_factory=dict)


class RegisterNodeOnboardingPayload(BaseModel):
    token: str = Field(min_length=16, max_length=512)
    name: str = Field(min_length=2, max_length=128)
    address: str = Field(min_length=3, max_length=256)
    labels: dict[str, str] = Field(default_factory=dict)


class NodeActionPayload(BaseModel):
    reason: str = Field(min_length=1, max_length=512)


class NodeCapacitySnapshot(BaseModel):
    id: str
    nodeId: str
    timestamp: str
    cpuAllocatableMillicores: int
    cpuUsedMillicores: int
    memoryAllocatableMb: int
    memoryUsedMb: int
    diskAllocatableGb: int
    diskUsedGb: int
    instanceCount: int


class NodeHeartbeatPayload(BaseModel):
    cpuAllocatableMillicores: int | None = Field(default=None, ge=0)
    cpuUsedMillicores: int | None = Field(default=None, ge=0)
    memoryAllocatableMb: int | None = Field(default=None, ge=0)
    memoryUsedMb: int | None = Field(default=None, ge=0)
    diskAllocatableGb: int | None = Field(default=None, ge=0)
    diskUsedGb: int | None = Field(default=None, ge=0)
    instanceCount: int | None = Field(default=None, ge=0)


class InstancePlacement(BaseModel):
    instanceId: str
    nodeId: str
    assignedAt: str
    status: Literal["assigned", "moving"]


class MoveInstancePayload(BaseModel):
    targetNodeId: str = Field(min_length=4, max_length=64)
    reason: str = Field(min_length=1, max_length=512)


class ProvisionInstancePayload(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,62}$")
    customer: str = Field(min_length=1, max_length=256)
    environment: str = Field(min_length=2, max_length=64)
    region: str = Field(min_length=2, max_length=64)
    channel: FeedChannel = "stable"
    profile: str = Field(default="standard", pattern=r"^[a-z0-9][a-z0-9-]{1,31}$")
    apiImageOverride: str | None = None
    uiImageOverride: str | None = None
    approvalRef: str | None = None
    idempotencyKey: str | None = Field(default=None, min_length=8, max_length=128)
    preferredNodeId: str | None = None
    dryRun: bool = False

    @model_validator(mode="after")
    def validate_live_approval(self) -> "ProvisionInstancePayload":
        if self.dryRun:
            return self
        if not (self.approvalRef or "").strip():
            raise ValueError("approvalRef is required for live provisioning")
        return self


class ProvisioningJob(BaseModel):
    id: str
    slug: str
    profile: str = "standard"
    status: ProvisioningStatus
    createdAt: str
    startedAt: str | None = None
    finishedAt: str | None = None
    nodeId: str | None = None
    instanceId: str | None = None
    tenantUrl: str | None = None
    dryRun: bool
    idempotencyKey: str | None = None
    cancelRequested: bool = False
    logs: list[str] = Field(default_factory=list)
    error: str | None = None
    dnsStatus: Literal["ok", "error", "skipped"] | None = None
    readinessStatus: Literal["ok", "error", "skipped"] | None = None
    readinessPolicy: str | None = None
    verificationSummary: str | None = None


class PaginatedProvisioningJobs(BaseModel):
    items: list[ProvisioningJob]
    total: int


class ProvisioningJobStep(BaseModel):
    id: str
    jobId: str
    ordinal: int
    name: str
    status: Literal["running", "ok", "error"]
    message: str
    timestamp: str


class ProvisioningReaperStatus(BaseModel):
    enabled: bool
    runningTimeoutSeconds: int
    reaperIntervalSeconds: int
    lastRunAt: str | None = None
    lastReapedCount: int = 0
    totalReapedCount: int = 0


class ProvisionPreflightPayload(BaseModel):
    region: str = Field(min_length=2, max_length=64)
    preferredNodeId: str | None = None


class ProvisionPreflightNode(BaseModel):
    id: str
    name: str
    region: str
    status: NodeStatus
    currentInstances: int
    maxInstances: int
    schedulable: bool
    reason: str | None = None


class ProvisionPreflightResult(BaseModel):
    region: str
    preferredNodeId: str | None = None
    selectedNodeId: str | None = None
    schedulable: bool
    reasons: list[str] = Field(default_factory=list)
    nodes: list[ProvisionPreflightNode] = Field(default_factory=list)


IntegrationProviderKey = Literal["microsoft365", "defender", "syncro"]
IntegrationConnectionStatus = Literal[
    "disconnected",
    "connected",
    "error",
    "reauth_required",
    "authorization_required",
]
IntegrationSyncRunStatus = Literal["queued", "running", "succeeded", "failed", "partial"]


class IntegrationProvider(BaseModel):
    id: IntegrationProviderKey
    name: str
    category: Literal["identity", "vulnerability", "psa", "rmm"]
    supportsOauth: bool
    capabilities: list[str] = Field(default_factory=list)
    description: str | None = None


class IntegrationConnection(BaseModel):
    id: str
    instanceId: str
    provider: IntegrationProviderKey
    displayName: str
    status: IntegrationConnectionStatus
    createdAt: str
    updatedAt: str
    lastSuccessAt: str | None = None
    lastError: str | None = None
    config: dict[str, object] = Field(default_factory=dict)
    capabilities: list[str] = Field(default_factory=list)


class CreateIntegrationConnectionPayload(BaseModel):
    instanceId: str = Field(min_length=1, max_length=64)
    provider: IntegrationProviderKey
    displayName: str = Field(min_length=2, max_length=256)
    config: dict[str, object] = Field(default_factory=dict)


class ConnectIntegrationPayload(BaseModel):
    oauthTenantId: str | None = Field(default=None, min_length=2, max_length=128)
    oauthClientId: str | None = Field(default=None, min_length=2, max_length=256)
    oauthClientSecret: str | None = Field(default=None, min_length=2, max_length=1024)
    oauthScopes: list[str] = Field(default_factory=list, max_length=32)
    apiBaseUrl: str | None = Field(default=None, min_length=8, max_length=512)
    apiToken: str | None = Field(default=None, min_length=8, max_length=2048)


class ConnectIntegrationResult(BaseModel):
    connection: IntegrationConnection
    status: IntegrationConnectionStatus
    authorizationUrl: str | None = None
    message: str | None = None


class IntegrationConnectionHealth(BaseModel):
    connectionId: str
    status: IntegrationConnectionStatus
    lastSuccessAt: str | None = None
    lastError: str | None = None
    requiresReauth: bool = False


class TriggerIntegrationSyncPayload(BaseModel):
    syncType: Literal["assets", "vulns", "tickets"] = "assets"
    trigger: Literal["manual", "scheduled", "webhook"] = "manual"


class IntegrationSyncRun(BaseModel):
    id: str
    instanceId: str
    connectionId: str
    provider: IntegrationProviderKey
    syncType: Literal["assets", "vulns", "tickets"]
    trigger: Literal["manual", "scheduled", "webhook"]
    status: IntegrationSyncRunStatus
    startedAt: str
    finishedAt: str | None = None
    stats: dict[str, int] = Field(default_factory=dict)
    errorSummary: str | None = None


class CreateIntegrationTicketPayload(BaseModel):
    instanceId: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=2, max_length=256)
    description: str = Field(min_length=2, max_length=4096)
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    findingId: str | None = Field(default=None, max_length=128)
    deviceName: str | None = Field(default=None, max_length=256)


class IntegrationTicketResult(BaseModel):
    provider: Literal["syncro"]
    ticketId: str
    ticketUrl: str | None = None
    status: Literal["created", "queued"]
