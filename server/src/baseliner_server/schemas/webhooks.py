from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")


class WebhookEndpointBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    url: str
    is_enabled: bool = True
    event_types: list[str] = Field(default_factory=list)
    headers: dict[str, str] = Field(default_factory=dict)


class WebhookEndpointCreate(WebhookEndpointBase):
    pass


class WebhookEndpointUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    url: str | None = None
    is_enabled: bool | None = None
    event_types: list[str] | None = None
    headers: dict[str, str] | None = None


class WebhookEndpointOut(ORMModel):
    id: str
    name: str
    url: str
    is_enabled: bool
    event_types: list[str]
    headers: dict[str, str]
    created_at: datetime
    updated_at: datetime
    created_by_actor_id: str | None = None


class WebhookEndpointCreateResponse(WebhookEndpointOut):
    secret: str


class WebhookEndpointsListResponse(BaseModel):
    items: list[WebhookEndpointOut]
    limit: int
    offset: int
    total: int


class WebhookDeliveryOut(ORMModel):
    id: str
    event_id: str
    event_type: str
    status: str
    attempt_count: int
    next_attempt_at: datetime
    last_error: str | None = None
    last_status_code: int | None = None
    last_response_snippet: str | None = None
    payload_hash: str | None = None
    created_at: datetime


class WebhookDeliveriesListResponse(BaseModel):
    items: list[WebhookDeliveryOut]
    limit: int
    offset: int
    total: int
