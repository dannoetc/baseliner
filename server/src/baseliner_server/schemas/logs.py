from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class LogEventOut(BaseModel):
    id: str
    ts: datetime
    level: str
    message: str
    data: dict[str, Any] = {}
    run_id: str
    run_item_id: str | None = None
    device_id: str | None = None
    correlation_id: str | None = None


class LogsListResponse(BaseModel):
    items: list[LogEventOut]
    limit: int
    next_cursor: str | None = None
