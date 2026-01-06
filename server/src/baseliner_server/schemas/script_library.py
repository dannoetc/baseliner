from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ScriptScope = Literal["global", "tenant"]


class ScriptLibraryItemSummary(BaseModel):
    id: str
    scope: ScriptScope
    tenant_id: str | None = None

    name: str
    description: str | None = None
    language: str
    sha256: str
    active: bool
    created_at: datetime
    updated_at: datetime
    created_by_actor_type: str | None = None
    created_by_actor_id: str | None = None


class ScriptLibraryItemDetail(ScriptLibraryItemSummary):
    body: str


class UpsertScriptLibraryItemRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    language: str = "powershell"
    body: str
    scope: ScriptScope | None = None
    tenant_id: str | None = None
    active: bool = True


class ScriptLibraryItemResponse(BaseModel):
    item: ScriptLibraryItemDetail


class ScriptLibraryItemsListResponse(BaseModel):
    items: list[ScriptLibraryItemSummary]
    total: int
    limit: int
    offset: int


class ScriptLibraryBodyResponse(BaseModel):
    id: str
    body: str
    sha256: str
