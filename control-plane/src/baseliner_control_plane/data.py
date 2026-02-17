from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Lock
from typing import TypeVar
from uuid import uuid4

from sqlalchemy import select

from .db import (
    CPActivity,
    CPApiToken,
    CPAuditEvent,
    CPFeedRevision,
    CPInstance,
    CPLibraryItem,
    CPUser,
    ControlPlaneDatabase,
)
from .models import (
    ActivityItem,
    AlertItem,
    ApiTokenInfo,
    AuditEntry,
    DashboardMetrics,
    FeedRevision,
    FeedRevisionDetail,
    InstanceDetail,
    InstanceEvent,
    InstanceFeedStatus,
    InstanceMetrics,
    InstanceSummary,
    LibraryItem,
    LibraryVersion,
    SettingsInfo,
    UserAccount,
)


def _now() -> str:
    return datetime.now(tz=UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


T = TypeVar("T")


def _paginate(items: list[T], page: int, page_size: int) -> tuple[list[T], int]:
    total = len(items)
    start = max(0, (page - 1) * page_size)
    return items[start : start + page_size], total


@dataclass
class ControlPlaneState:
    db: ControlPlaneDatabase
    lock: Lock = field(default_factory=Lock)

    @classmethod
    def from_database(cls, db: ControlPlaneDatabase) -> "ControlPlaneState":
        state = cls(db=db)
        state.seed_if_empty()
        return state

    def seed_if_empty(self) -> None:
        with self.db.session() as session:
            has_instances = session.scalar(select(CPInstance.id).limit(1)) is not None
            if has_instances:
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
                        metrics_json={"devices": 1240, "policies": 38, "runs24h": 512, "failures24h": 9},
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
                session.add(CPAuditEvent(**event))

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

    def _instance_summary(self, row: CPInstance) -> InstanceSummary:
        return InstanceSummary(
            id=row.id,
            slug=row.slug,
            customer=row.customer,
            environment=row.environment,
            region=row.region,
            health=row.health,
            lastHeartbeat=row.last_heartbeat,
            channel=row.channel,
            lastRevision=row.last_revision,
            syncStatus=row.sync_status,
            frozen=row.frozen,
            tenantUrl=row.tenant_url,
        )

    def _instance_detail(self, row: CPInstance) -> InstanceDetail:
        return InstanceDetail(
            **self._instance_summary(row).model_dump(),
            metrics=InstanceMetrics.model_validate(row.metrics_json),
            recentEvents=[InstanceEvent.model_validate(event) for event in row.recent_events_json],
            feedStatus=InstanceFeedStatus.model_validate(row.feed_status_json),
        )

    def _library_item(self, row: CPLibraryItem) -> LibraryItem:
        return LibraryItem(
            id=row.id,
            name=row.name,
            type=row.type,
            supportTier=row.support_tier,
            deprecated=row.deprecated,
            latestVersion=row.latest_version,
            versions=[LibraryVersion.model_validate(item) for item in row.versions_json],
        )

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

    def dashboard_metrics(self) -> DashboardMetrics:
        with self.db.session() as session:
            items = session.scalars(select(CPInstance)).all()
        return DashboardMetrics(
            totalInstances=len(items),
            healthyInstances=len([i for i in items if i.health == "healthy"]),
            offlineInstances=len([i for i in items if i.health == "offline"]),
            outOfDateFeed=len([i for i in items if i.sync_status in {"pending", "failed"}]),
            syncFailures24h=len([i for i in items if i.sync_status == "failed"]),
        )

    def dashboard_alerts(self) -> list[AlertItem]:
        with self.db.session() as session:
            items = session.scalars(select(CPInstance)).all()
        alerts: list[AlertItem] = []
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
            elif item.sync_status == "pending":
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
            rows = session.scalars(select(CPUser)).all()
        return {
            row.id: UserAccount(
                id=row.id,
                name=row.name,
                email=row.email,
                role=row.role,
                lastActive=row.last_active,
            )
            for row in rows
        }

    def get_instances(
        self,
        search: str | None,
        health: str | None,
        sync_status: str | None,
        channel: str | None,
        region: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[InstanceSummary], int]:
        with self.db.session() as session:
            items = [self._instance_summary(row) for row in session.scalars(select(CPInstance)).all()]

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
            items = [i for i in items if i.syncStatus == sync_status]
        if channel:
            items = [i for i in items if i.channel == channel]
        if region:
            items = [i for i in items if i.region == region]
        return _paginate(items, page, page_size)

    def get_instance(self, instance_id: str) -> InstanceDetail:
        with self.db.session() as session:
            row = session.get(CPInstance, instance_id)
            if row is None:
                row = session.scalars(select(CPInstance).order_by(CPInstance.id.asc())).first()
                if row is None:
                    raise LookupError("no instances available")
            return self._instance_detail(row)

    def trigger_sync(self, instance_id: str, reason: str, force: bool) -> None:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPInstance, instance_id)
                if row is None:
                    return
                row.sync_status = "pending" if not force else "synced"
                row.last_heartbeat = _now()
                feed_status = dict(row.feed_status_json)
                feed_status["lastCheckedAt"] = _now()
                row.feed_status_json = feed_status

                events = list(row.recent_events_json)
                events.insert(
                    0,
                    {
                        "id": str(uuid4()),
                        "message": f"Manual sync requested ({reason})",
                        "timestamp": _now(),
                        "type": "sync",
                    },
                )
                row.recent_events_json = events[:20]

                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor="operator@local",
                        action="instance.sync",
                        instance_id=instance_id,
                        instance_name=row.customer,
                        timestamp=_now(),
                        metadata_json={"reason": reason, "force": str(force).lower()},
                    )
                )
                session.add(
                    CPActivity(
                        id=str(uuid4()),
                        type="instance_sync",
                        message=f"{row.customer} sync triggered",
                        timestamp=_now(),
                        instance_id=instance_id,
                        revision=None,
                        channel=None,
                    )
                )

    def set_freeze(self, instance_id: str, frozen: bool, reason: str) -> None:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPInstance, instance_id)
                if row is None:
                    return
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

                action = "instance.freeze" if frozen else "instance.unfreeze"
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor="operator@local",
                        action=action,
                        instance_id=instance_id,
                        instance_name=row.customer,
                        timestamp=_now(),
                        metadata_json={"reason": reason},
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

    def library(self, item_type: str) -> list[LibraryItem]:
        with self.db.session() as session:
            rows = session.scalars(select(CPLibraryItem).where(CPLibraryItem.type == item_type)).all()
        return [self._library_item(row) for row in rows]

    def library_detail(self, item_type: str, item_id: str) -> LibraryItem:
        with self.db.session() as session:
            row = session.get(CPLibraryItem, item_id)
            if row is not None and row.type == item_type:
                return self._library_item(row)

            fallback = session.scalars(
                select(CPLibraryItem).where(CPLibraryItem.type == item_type).order_by(CPLibraryItem.id.asc())
            ).first()
            if fallback is None:
                raise LookupError("library item not found")
            return self._library_item(fallback)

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
            fallback = session.scalars(select(CPFeedRevision).order_by(CPFeedRevision.published_at.desc())).first()
            if fallback is None:
                raise LookupError("revision not found")
            return self._revision_detail(fallback)

    def create_revision(self, channel: str, notes: str, scripts_count: int, software_count: int) -> str:
        with self.lock:
            revision = f"draft-{datetime.now(tz=UTC).strftime('%Y%m%d-%H%M%S')}"
            with self.db.session() as session:
                scripts = [self._library_item(row).model_dump() for row in session.scalars(
                    select(CPLibraryItem).where(CPLibraryItem.type == "script")
                ).all()]
                software = [self._library_item(row).model_dump() for row in session.scalars(
                    select(CPLibraryItem).where(CPLibraryItem.type == "software")
                ).all()]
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

    def publish_revision(self, revision: str) -> None:
        with self.lock:
            with self.db.session() as session:
                row = session.get(CPFeedRevision, revision)
                if row is None:
                    return
                row.status = "published"
                row.signature = "ed25519:generated"
                row.download_url = f"/feed/revisions/{row.channel}/{row.revision}"
                session.add(
                    CPAuditEvent(
                        id=str(uuid4()),
                        actor="publisher@local",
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

    def audit(
        self,
        search: str | None,
        action: str | None,
        instance: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[AuditEntry], int]:
        with self.db.session() as session:
            rows = session.scalars(select(CPAuditEvent).order_by(CPAuditEvent.timestamp.desc())).all()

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
            with self.db.session() as session:
                session.add(
                    CPUser(
                        id=user_id,
                        name=name,
                        email=email,
                        role=role,
                        last_active=_now(),
                    )
                )

    def update_user_role(self, user_id: str, role: str) -> None:
        with self.lock:
            with self.db.session() as session:
                user = session.get(CPUser, user_id)
                if user is None:
                    return
                user.role = role
                user.last_active = _now()

    def settings(self, app_name: str, environment: str, region: str, version: str) -> SettingsInfo:
        return SettingsInfo(
            appName=app_name,
            feedPublicKey="ED25519:7hNQ...mR6W",
            environment=environment,
            region=region,
            controlPlaneVersion=version,
        )
