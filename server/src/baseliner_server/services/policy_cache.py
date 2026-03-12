from __future__ import annotations

import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.db.models import Device
from baseliner_server.services.policy_compiler import PolicySnapshot


@dataclass(frozen=True)
class PolicyCacheKey:
    tenant_id: uuid.UUID
    device_id: uuid.UUID
    policy_generation: int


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


def mark_device_policies_invalidated(
    db: Session, *, device_ids: list[uuid.UUID], tenant_id: uuid.UUID | None = None
) -> None:
    if not device_ids:
        return
    stmt = update(Device).where(Device.id.in_(device_ids))
    lookup = select(Device.id, Device.tenant_id).where(Device.id.in_(device_ids))
    if tenant_id is not None:
        stmt = stmt.where(Device.tenant_id == tenant_id)
        lookup = lookup.where(Device.tenant_id == tenant_id)
    devices = db.execute(lookup).all()
    if not devices:
        return

    now = datetime.now(timezone.utc)
    db.execute(
        stmt.values(
            policy_invalidated_at=now,
            policy_cache_generation=func.coalesce(Device.policy_cache_generation, 0) + 1,
        )
    )
    policy_snapshot_cache.invalidate_devices([(row.tenant_id, row.id) for row in devices])


policy_snapshot_cache = PolicySnapshotCache(
    ttl_seconds=getattr(settings, "policy_cache_ttl_seconds", 60),
    max_size=getattr(settings, "policy_cache_max_size", 5000),
)
