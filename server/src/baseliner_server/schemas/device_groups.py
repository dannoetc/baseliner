from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, model_validator


class DeviceGroupCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    active: bool = True


class DeviceGroupUpdate(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    active: bool | None = None


class DeviceGroupOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    description: str | None
    active: bool
    created_at: datetime
    updated_at: datetime


class DeviceGroupMembershipOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    group_id: uuid.UUID
    device_id: uuid.UUID
    created_at: datetime


class DeviceGroupAddMembers(BaseModel):
    device_ids: list[uuid.UUID]


class PolicyAssignTargetRequest(BaseModel):
    tenant_id: uuid.UUID
    policy_name: Annotated[str, Field(min_length=1, max_length=200)]

    # Exactly one of these must be provided.
    device_key: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    group_id: uuid.UUID | None = None

    priority: int = 50
    active: bool = True
    mode: str = "enforce"

    @model_validator(mode="after")
    def _validate_oneof(self) -> "PolicyAssignTargetRequest":
        if bool(self.device_key) == bool(self.group_id):
            raise ValueError("Exactly one of device_key or group_id is required")
        return self


class PolicyAssignTargetResponse(BaseModel):
    ok: bool
