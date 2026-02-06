"""Schemas for the Software Library (global catalog + local items)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

SoftwareScope = Literal["global", "local", "tenant"]
SoftwareSupportTier = Literal["supported", "community", "local"]
SoftwareSourceType = Literal["winget", "powershell"]
SoftwareVersionStatus = Literal["draft", "published", "deprecated"]
FeedChannel = Literal["stable", "beta"]


class SoftwareLibraryVersionSummary(BaseModel):
    id: str
    software_item_id: str
    status: SoftwareVersionStatus
    feed_channel: FeedChannel = "stable"
    schema_version: int
    definition_sha256: str
    message: str | None = None
    created_at: datetime
    created_by: str | None = None


class SoftwareLibraryVersionDetail(SoftwareLibraryVersionSummary):
    definition_json: dict[str, Any]


class SoftwareLibraryItemSummary(BaseModel):
    id: str
    scope: SoftwareScope
    tenant_id: str | None = None

    name: str
    publisher: str | None = None
    category: str | None = None
    description: str | None = None

    source_type: SoftwareSourceType
    winget_id: str | None = None
    winget_source: str | None = None
    winget_version: str | None = None
    pre_install_script_id: str | None = None
    post_install_script_id: str | None = None

    support_tier: SoftwareSupportTier = "local"
    origin_item_id: str | None = None
    origin_version_id: str | None = None
    latest_published_version_id: str | None = None
    latest_published_version: SoftwareLibraryVersionSummary | None = None
    upstream_latest_version_id: str | None = None
    upstream_has_updates: bool = False
    diverged_from_origin: bool = False

    install_timeout_seconds: int | None = None

    last_validated_at: datetime | None = None
    last_validation_error: str | None = None

    active: bool
    deprecated: bool = False
    created_at: datetime
    updated_at: datetime


class SoftwareLibraryItemDetail(SoftwareLibraryItemSummary):
    # Script bodies are only returned for detail endpoints (never list endpoints).
    ps_script: str | None = None
    ps_uninstall_script: str | None = None
    detect_script: str | None = None

    definition_json: dict[str, Any] | None = None
    definition_sha256: str | None = None

    created_by_actor_type: str | None = None
    created_by_actor_id: str | None = None


class UpsertSoftwareLibraryItemRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    publisher: str | None = Field(default=None, max_length=200)
    description: str | None = None
    category: str | None = Field(default=None, max_length=64)

    source_type: SoftwareSourceType

    # Winget
    winget_id: str | None = Field(default=None, max_length=255)
    winget_source: str | None = Field(default=None, max_length=64)
    winget_version: str | None = Field(default=None, max_length=64)

    # PowerShell
    ps_script: str | None = None
    ps_uninstall_script: str | None = None
    detect_script: str | None = None

    install_timeout_seconds: int | None = None
    active: bool = True
    pre_install_script_id: str | None = None
    post_install_script_id: str | None = None

    scope: SoftwareScope | None = None
    message: str | None = None


class SoftwareVersionCreateRequest(BaseModel):
    definition_json: dict[str, Any]
    message: str | None = None
    feed_channel: FeedChannel = "stable"


class SoftwareLibraryCloneRequest(BaseModel):
    new_name: str | None = Field(default=None, max_length=200)
    notes: str | None = None


class SoftwareLibrarySetLatestRequest(BaseModel):
    version_id: str


class SoftwareWhereUsedPolicyRef(BaseModel):
    policy_id: str
    policy_name: str
    reference_type: str
    referenced_version_id: str | None = None


class SoftwareWhereUsedResponse(BaseModel):
    items: list[SoftwareWhereUsedPolicyRef]


class SoftwareLibraryItemsListResponse(BaseModel):
    items: list[SoftwareLibraryItemSummary]
    total: int | None = None
    limit: int | None = None
    offset: int | None = None


class SoftwareLibraryItemResponse(BaseModel):
    item: SoftwareLibraryItemDetail


class SoftwareLibraryVersionsListResponse(BaseModel):
    items: list[SoftwareLibraryVersionSummary]


class SoftwareLibraryVersionResponse(BaseModel):
    version: SoftwareLibraryVersionDetail


class SoftwareVersionPublishResponse(BaseModel):
    version: SoftwareLibraryVersionSummary
    item: SoftwareLibraryItemDetail


class SoftwareLibraryScriptResponse(BaseModel):
    id: str
    kind: Literal["detect", "install", "uninstall"]
    script: str
    sha256: str


class SoftwareLibraryValidationResult(BaseModel):
    ok: bool
    errors: list[str] = []
    warnings: list[str] = []


class SoftwareLibraryValidateResponse(BaseModel):
    result: SoftwareLibraryValidationResult
    item: SoftwareLibraryItemSummary
