from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, model_validator

from baseliner_server.db.models import MembershipRole


class TenantMember(BaseModel):
    user_id: str
    email: str | None = None
    display_name: str | None = None
    role: MembershipRole
    created_at: datetime
    issuer: str | None = None
    subject: str | None = None


class TenantMembersListResponse(BaseModel):
    items: list[TenantMember]


class UpsertTenantMemberRequest(BaseModel):
    user_id: str | None = None
    email: str | None = None
    issuer: str | None = None
    subject: str | None = None
    role: MembershipRole

    @model_validator(mode="after")
    def _validate_lookup(self) -> "UpsertTenantMemberRequest":
        provided = [bool(self.user_id), bool(self.email), bool(self.issuer or self.subject)]
        if sum(provided) != 1:
            raise ValueError("Provide exactly one of user_id, email, or issuer+subject")
        if (self.issuer and not self.subject) or (self.subject and not self.issuer):
            raise ValueError("issuer and subject must both be provided")
        return self


class UpdateTenantMemberRoleRequest(BaseModel):
    role: MembershipRole


class TenantMembershipResponse(BaseModel):
    member: TenantMember


class RemoveTenantMemberResponse(BaseModel):
    removed: bool
    user_id: uuid.UUID
    tenant_id: uuid.UUID
