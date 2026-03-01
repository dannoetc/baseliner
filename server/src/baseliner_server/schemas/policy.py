from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class EffectivePolicyResponse(BaseModel):
    policy_id: str | None = None
    policy_name: str | None = None
    schema_version: str | None = None
    mode: str = "enforce"
    document: dict[str, Any] = Field(default_factory=dict)

    # new
    effective_policy_hash: str | None = None
    sources: list[dict[str, Any]] = Field(default_factory=list)

    # operator/debug compile metadata (why each resource was selected)
    # NOTE: not used by the agent; not included in effective_policy_hash.
    compile: dict[str, Any] = Field(default_factory=dict)
    agent_settings: dict[str, Any] = Field(default_factory=dict)
    agent_settings_meta: dict[str, Any] = Field(default_factory=dict)

    # Policy invalidation tracking: if present, indicates the device's effective policy
    # was recently invalidated (e.g., due to group membership or assignment changes).
    # Client should clear its policy cache when this value changes.
    policy_invalidated_at: datetime | None = None


class DevicePolicyEnvelopeResponse(BaseModel):
    """Device policy response.

    Some consumers (including older dev clients/tests) expect an envelope with
    an `effective_policy` object. The agent client expects the effective policy
    fields at the top-level.

    To remain backwards compatible for both shapes, we return both:
      - `effective_policy`: the full effective policy object
      - top-level fields mirroring EffectivePolicyResponse
    """

    effective_policy: EffectivePolicyResponse

    # Flattened (legacy) fields
    policy_id: str | None = None
    policy_name: str | None = None
    schema_version: str | None = None
    mode: str = "enforce"
    document: dict[str, Any] = Field(default_factory=dict)
    effective_policy_hash: str | None = None
    sources: list[dict[str, Any]] = Field(default_factory=list)
    compile: dict[str, Any] = Field(default_factory=dict)
    agent_settings: dict[str, Any] = Field(default_factory=dict)
    agent_settings_meta: dict[str, Any] = Field(default_factory=dict)

    # Policy invalidation tracking: mirrored from EffectivePolicyResponse
    policy_invalidated_at: datetime | None = None
