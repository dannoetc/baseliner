from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.db.models import Device, DeviceGroupMembership, Policy, PolicyAssignment
from baseliner_server.services.policy_compiler import PolicySnapshot


@dataclass(frozen=True)
class PolicyCacheKey:
    tenant_id: uuid.UUID
    device_id: uuid.UUID
    policy_invalidated_at: datetime | None
    fingerprint: str


@dataclass
class PolicyCacheEntry:
    key: PolicyCacheKey
    snapshot: dict[str, Any]
    expires_at: float


class PolicySnapshotCache:
    def __init__(self, *, ttl_seconds: int = 60, max_size: int = 5000) -> None:
        self.ttl_seconds = max(1, int(ttl_seconds))
        self.max_size = max(1, int(max_size))
        self._lock = threading.Lock()
        self._entries: OrderedDict[PolicyCacheKey, PolicyCacheEntry] = OrderedDict()

    def get(self, key: PolicyCacheKey) -> PolicySnapshot | None:
        now = time.time()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return PolicySnapshot(
                mode=str(entry.snapshot.get("mode") or "enforce"),
                policy=dict(entry.snapshot.get("policy") or {}),
                meta=dict(entry.snapshot.get("meta") or {}),
            )

    def put(self, key: PolicyCacheKey, snapshot: PolicySnapshot) -> None:
        now = time.time()
        payload = {
            "mode": snapshot.mode,
            "policy": dict(snapshot.policy or {}),
            "meta": dict(snapshot.meta or {}),
        }
        with self._lock:
            self._entries[key] = PolicyCacheEntry(
                key=key,
                snapshot=payload,
                expires_at=now + self.ttl_seconds,
            )
            self._entries.move_to_end(key)
            self._evict_if_needed(now)

    def invalidate_device(self, *, tenant_id: uuid.UUID, device_id: uuid.UUID) -> None:
        with self._lock:
            doomed = [
                key
                for key in self._entries.keys()
                if key.tenant_id == tenant_id and key.device_id == device_id
            ]
            for key in doomed:
                self._entries.pop(key, None)

    def invalidate_devices(self, devices: list[tuple[uuid.UUID, uuid.UUID]]) -> None:
        if not devices:
            return
        for tenant_id, device_id in devices:
            self.invalidate_device(tenant_id=tenant_id, device_id=device_id)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def _evict_if_needed(self, now: float) -> None:
        expired = [k for k, v in self._entries.items() if v.expires_at <= now]
        for key in expired:
            self._entries.pop(key, None)
        while len(self._entries) > self.max_size:
            self._entries.popitem(last=False)


def build_policy_cache_fingerprint(db: Session, device: Device) -> str:
    group_ids = db.scalars(
        select(DeviceGroupMembership.group_id).where(
            DeviceGroupMembership.tenant_id == device.tenant_id,
            DeviceGroupMembership.device_id == device.id,
            DeviceGroupMembership.matched.is_(True),
        )
    ).all()

    assignment_clause = (
        (PolicyAssignment.device_id == device.id)
        if not group_ids
        else (
            (PolicyAssignment.device_id == device.id) | (PolicyAssignment.group_id.in_(group_ids))
        )
    )

    rows = db.execute(
        select(
            PolicyAssignment.id,
            PolicyAssignment.policy_id,
            PolicyAssignment.priority,
            PolicyAssignment.mode,
            PolicyAssignment.active,
            PolicyAssignment.updated_at,
            PolicyAssignment.created_at,
            PolicyAssignment.group_id,
            PolicyAssignment.device_id,
            Policy.updated_at.label("policy_updated_at"),
        )
        .where(
            PolicyAssignment.tenant_id == device.tenant_id,
            PolicyAssignment.active.is_(True),
            assignment_clause,
        )
        .join(Policy, Policy.id == PolicyAssignment.policy_id)
    ).all()

    serializable = [
        {
            "assignment_id": str(r.id),
            "policy_id": str(r.policy_id),
            "priority": int(r.priority),
            "mode": str(getattr(r.mode, "value", r.mode)),
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "group_id": str(r.group_id) if r.group_id else None,
            "device_id": str(r.device_id) if r.device_id else None,
            "policy_updated_at": r.policy_updated_at.isoformat() if r.policy_updated_at else None,
        }
        for r in rows
    ]
    serializable.sort(
        key=lambda r: (
            r["priority"],
            r["assignment_id"],
            r["updated_at"] or "",
            r["created_at"] or "",
        )
    )
    raw = json.dumps(serializable, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


policy_snapshot_cache = PolicySnapshotCache(
    ttl_seconds=getattr(settings, "policy_cache_ttl_seconds", 60),
    max_size=getattr(settings, "policy_cache_max_size", 5000),
)
