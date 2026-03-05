from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class EnqueueDeviceCommandRequest(BaseModel):
    type: str = Field(min_length=1, max_length=32)
    payload: dict[str, Any] = Field(default_factory=dict)
    ttl_seconds: int | None = Field(default=None, ge=1, le=60 * 60 * 24 * 30)
    priority: int = Field(default=100, ge=1, le=1000)


class CompleteDeviceCommandRequest(BaseModel):
    status: str = Field(min_length=1, max_length=16)
    output: str | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class DeviceCommandProgressRequest(BaseModel):
    phase: str = Field(min_length=1, max_length=32)
    level: str = Field(default="info", min_length=1, max_length=16)
    message: str = Field(min_length=1, max_length=2000)
    data: dict[str, Any] = Field(default_factory=dict)
    ts: datetime | None = None


class DeviceCommandRecord(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    device_id: uuid.UUID
    type: str
    payload: dict[str, Any]
    priority: int = 100
    status: str
    created_at: datetime
    expires_at: datetime | None = None

    leased_at: datetime | None = None
    lease_expires_at: datetime | None = None
    leased_by_device_id: uuid.UUID | None = None

    completed_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    last_progress_at: datetime | None = None
    last_progress_message: str | None = None
    progress_state: str | None = None
    output: str | None = None
    error: str | None = None


class DeviceCommandListResponse(BaseModel):
    items: list[DeviceCommandRecord]
    limit: int
    offset: int
    total: int


class DeviceCommandQueueTelemetry(BaseModel):
    pending_count: int
    leased_count: int
    running_count: int
    oldest_pending_age_seconds: int
    average_lease_latency_seconds: float
    p95_lease_latency_seconds: float


class DeviceCommandEventRecord(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    command_id: uuid.UUID
    device_id: uuid.UUID
    sequence: int
    phase: str
    level: str
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class DeviceCommandEventListResponse(BaseModel):
    items: list[DeviceCommandEventRecord]
    limit: int
    total: int
