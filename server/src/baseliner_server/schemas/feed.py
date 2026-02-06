from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class FeedSyncStatus(BaseModel):
    last_checked_at: datetime | None = None
    last_applied_revision: str | None = None
    last_applied_at: datetime | None = None
    last_error: str | None = None
    channel: str
    frozen: bool


class FeedSyncRunResponse(BaseModel):
    applied: bool
    feed_revision: str | None = None
    scripts_added: int = 0
    script_versions_added: int = 0
    software_added: int = 0
    software_versions_added: int = 0
    message: str | None = None


class FeedFreezeRequest(BaseModel):
    frozen: bool
