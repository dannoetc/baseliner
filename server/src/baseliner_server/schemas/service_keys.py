import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class CreateServiceApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    scopes: list[str]


class ServiceApiKeySummary(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None


class CreateServiceApiKeyResponse(BaseModel):
    id: uuid.UUID
    name: str
    scopes: list[str]
    created_at: datetime
    token: str


class ServiceApiKeyListResponse(BaseModel):
    items: list[ServiceApiKeySummary]
    total: int
    limit: int
    offset: int
