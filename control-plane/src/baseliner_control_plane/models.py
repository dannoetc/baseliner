from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

HealthStatus = Literal["healthy", "degraded", "offline"]
SyncStatus = Literal["synced", "pending", "failed", "frozen"]
FeedChannel = Literal["stable", "beta"]
SupportTier = Literal["supported", "community", "local"]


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
    type: Literal["feed_publish", "instance_sync", "instance_freeze", "instance_unfreeze"]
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


class InstanceEvent(BaseModel):
    id: str
    message: str
    timestamp: str
    type: Literal["sync", "freeze", "alert", "heartbeat"]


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


class LibraryVersion(BaseModel):
    id: str
    version: str
    createdAt: str
    status: Literal["published", "draft", "deprecated"]
    sha256: str


class LibraryItem(BaseModel):
    id: str
    name: str
    type: Literal["software", "script"]
    supportTier: SupportTier
    deprecated: bool
    latestVersion: str
    versions: list[LibraryVersion]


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


class SettingsInfo(BaseModel):
    appName: str
    feedPublicKey: str
    environment: str
    region: str
    controlPlaneVersion: str


class PaginatedInstances(BaseModel):
    items: list[InstanceSummary]
    total: int


class PaginatedAudit(BaseModel):
    items: list[AuditEntry]
    total: int


class SyncRequest(BaseModel):
    reason: str = Field(min_length=1)
    force: bool = False


class FreezeRequest(BaseModel):
    frozen: bool
    reason: str = Field(min_length=1)


class CreateRevisionPayload(BaseModel):
    channel: FeedChannel
    notes: str
    scripts: list[dict[str, str]]
    software: list[dict[str, str]]


class RevisionCreated(BaseModel):
    revision: str


class InviteUserPayload(BaseModel):
    name: str = Field(min_length=1)
    email: str = Field(min_length=3)
    role: Literal["Superadmin", "Operator", "Viewer"]


class UpdateRolePayload(BaseModel):
    role: Literal["Superadmin", "Operator", "Viewer"]


class ApiTokenInfo(BaseModel):
    id: str
    label: str
    createdAt: str
