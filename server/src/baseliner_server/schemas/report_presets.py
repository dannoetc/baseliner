from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ReportPresetCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    report_slug: str = Field(min_length=1, max_length=64)
    filters_json: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False


class ReportPresetUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    report_slug: str | None = Field(default=None, min_length=1, max_length=64)
    filters_json: dict[str, Any] | None = None
    is_default: bool | None = None


class ReportPresetResponse(BaseModel):
    preset_id: str
    name: str
    report_slug: str
    filters_json: dict[str, Any] = Field(default_factory=dict)
    is_default: bool
    created_by: str
    updated_by: str
    created_at: datetime
    updated_at: datetime


class ReportPresetListResponse(BaseModel):
    items: list[ReportPresetResponse] = Field(default_factory=list)
    total: int
