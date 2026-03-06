from __future__ import annotations

import asyncio
from dataclasses import dataclass

from baseliner_server.observability.metrics import (
    record_admin_log_stream_event,
    set_admin_log_streams_active,
)


@dataclass(slots=True)
class LogTailStreamLease:
    tenant_id: str
    global_remaining: int
    tenant_remaining: int


class LogTailStreamLimitExceeded(Exception):
    def __init__(self, *, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


class LogTailStreamRegistry:
    def __init__(self, *, max_global: int, max_per_tenant: int) -> None:
        self._max_global = max(1, int(max_global))
        self._max_per_tenant = max(1, int(max_per_tenant))
        self._lock = asyncio.Lock()
        self._active_total = 0
        self._active_by_tenant: dict[str, int] = {}
        set_admin_log_streams_active(active=self._active_total)

    async def acquire(self, tenant_id: str) -> LogTailStreamLease:
        tenant_key = (tenant_id or "").strip() or "unknown"
        async with self._lock:
            if self._active_total >= self._max_global:
                record_admin_log_stream_event(outcome="rejected", reason="global_limit")
                raise LogTailStreamLimitExceeded(
                    reason="global_limit",
                    detail="Live log stream capacity reached. Retry shortly.",
                )

            tenant_active = self._active_by_tenant.get(tenant_key, 0)
            if tenant_active >= self._max_per_tenant:
                record_admin_log_stream_event(outcome="rejected", reason="tenant_limit")
                raise LogTailStreamLimitExceeded(
                    reason="tenant_limit",
                    detail="Tenant live log stream limit reached. Close another stream and retry.",
                )

            self._active_total += 1
            self._active_by_tenant[tenant_key] = tenant_active + 1
            set_admin_log_streams_active(active=self._active_total)
            record_admin_log_stream_event(outcome="opened", reason="accepted")
            return LogTailStreamLease(
                tenant_id=tenant_key,
                global_remaining=max(0, self._max_global - self._active_total),
                tenant_remaining=max(0, self._max_per_tenant - self._active_by_tenant[tenant_key]),
            )

    async def release(self, lease: LogTailStreamLease | None) -> None:
        if lease is None:
            return
        tenant_key = (lease.tenant_id or "").strip() or "unknown"
        async with self._lock:
            current_tenant = self._active_by_tenant.get(tenant_key, 0)
            if current_tenant <= 1:
                self._active_by_tenant.pop(tenant_key, None)
            else:
                self._active_by_tenant[tenant_key] = current_tenant - 1
            self._active_total = max(0, self._active_total - 1)
            set_admin_log_streams_active(active=self._active_total)
