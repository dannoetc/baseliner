"""Schemas for the Software Library (global catalog + tenant items).

List responses exclude script bodies by default to reduce accidental exposure in logs/UI.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SoftwareScope = Literal["global", "tenant"]
SoftwareSourceType = Literal["winget", "powershell"]


class SoftwareLibraryItemSummary(BaseModel):
    id: str
    scope: SoftwareScope
    tenant_id: str | None = None

    name: str
    publisher: str | None = None
    category: str | None = None

    source_type: SoftwareSourceType
    winget_id: str | None = None
    winget_source: str | None = None
    winget_version: str | None = None
    pre_install_script_id: str | None = None
    post_install_script_id: str | None = None

    install_timeout_seconds: int | None = None

    last_validated_at: datetime | None = None
    last_validation_error: str | None = None

    active: bool
    created_at: datetime
    updated_at: datetime


class SoftwareLibraryItemDetail(SoftwareLibraryItemSummary):
    description: str | None = None

    # Script bodies are only returned for detail endpoints (never list endpoints).
    ps_script: str | None = None
    ps_uninstall_script: str | None = None
    detect_script: str | None = None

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


class SoftwareLibraryItemsListResponse(BaseModel):
    items: list[SoftwareLibraryItemSummary]


class SoftwareLibraryItemResponse(BaseModel):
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
