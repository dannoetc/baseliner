from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ScriptScope = Literal["global", "local"]
ScriptSupportTier = Literal["supported", "community", "local"]
ScriptVersionStatus = Literal["draft", "published", "deprecated"]
FeedChannel = Literal["stable", "beta"]


class ScriptLibraryVersionSummary(BaseModel):
    id: str
    script_item_id: str
    status: ScriptVersionStatus
    feed_channel: FeedChannel = "stable"
    content_sha256: str
    message: str | None = None
    created_at: datetime
    created_by: str | None = None


class ScriptLibraryVersionDetail(ScriptLibraryVersionSummary):
    content: str


class ScriptLibraryItemSummary(BaseModel):
    id: str
    scope: ScriptScope
    tenant_id: str | None = None

    name: str
    description: str | None = None
    language: str
    sha256: str
    support_tier: ScriptSupportTier
    active: bool
    deprecated: bool = False
    origin_item_id: str | None = None
    origin_version_id: str | None = None
    latest_published_version_id: str | None = None
    latest_published_version: ScriptLibraryVersionSummary | None = None
    upstream_latest_version_id: str | None = None
    upstream_has_updates: bool = False
    diverged_from_origin: bool = False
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
    support_tier: ScriptSupportTier | None = None
    tenant_id: str | None = None
    active: bool = True
    message: str | None = None


class ScriptVersionCreateRequest(BaseModel):
    content: str = Field(..., min_length=1)
    message: str | None = None
    feed_channel: FeedChannel = "stable"


class ScriptVersionPublishResponse(BaseModel):
    version: ScriptLibraryVersionSummary
    item: ScriptLibraryItemDetail


class ScriptLibraryCloneRequest(BaseModel):
    new_name: str | None = Field(default=None, max_length=200)
    notes: str | None = None


class ScriptLibrarySetLatestRequest(BaseModel):
    version_id: str


class ScriptLibraryItemResponse(BaseModel):
    item: ScriptLibraryItemDetail


class ScriptLibraryItemsListResponse(BaseModel):
    items: list[ScriptLibraryItemSummary]
    total: int
    limit: int
    offset: int


class ScriptLibraryVersionsListResponse(BaseModel):
    items: list[ScriptLibraryVersionSummary]


class ScriptLibraryVersionResponse(BaseModel):
    version: ScriptLibraryVersionDetail


class ScriptLibraryBodyResponse(BaseModel):
    id: str
    body: str
    sha256: str


class ScriptWhereUsedPolicyRef(BaseModel):
    policy_id: str
    policy_name: str
    reference_type: str
    referenced_version_id: str | None = None


class ScriptWhereUsedResponse(BaseModel):
    items: list[ScriptWhereUsedPolicyRef]
