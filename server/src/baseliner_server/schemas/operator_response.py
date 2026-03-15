from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ResponseItemSummary(BaseModel):
    response_id: str
    source_type: Literal["incident"] = "incident"
    incident_id: str
    title: str
    detail: str
    severity: str
    status: str
    assignee: str | None = None
    assignee_user_id: str | None = None
    assignee_display_name: str | None = None
    assignee_email: str | None = None
    device_id: str | None = None
    hostname: str | None = None
    route: str
    updated_at: datetime | None = None


class ResponseTimelineEvent(BaseModel):
    event_id: str
    incident_id: str | None = None
    event_type: str
    title: str
    detail: str | None = None
    route: str | None = None
    actor: str | None = None
    created_at: datetime


class OperatorNotification(BaseModel):
    notification_id: str
    event_type: str
    title: str
    message: str
    level: Literal["info", "success", "warning", "error"] = "info"
    route: str | None = None
    actor: str | None = None
    created_at: datetime
    data: dict[str, object] = Field(default_factory=dict)


class OperatorNotificationListResponse(BaseModel):
    items: list[OperatorNotification] = Field(default_factory=list)
    limit: int = 20
