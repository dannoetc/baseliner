from typing import Any

from pydantic import BaseModel, Field, field_validator


class EnrollRequest(BaseModel):
    enroll_token: str = Field(..., min_length=10)

    device_key: str = Field(..., min_length=1, max_length=128)
    hostname: str | None = None
    os: str | None = "windows"
    os_version: str | None = None
    arch: str | None = None
    agent_version: str | None = None
    tags: dict[str, Any] = Field(default_factory=dict)

    @field_validator("tags", mode="before")
    @classmethod
    def _coerce_tags(cls, value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if isinstance(value, list):
            return {str(item): True for item in value}
        return value


class EnrollResponse(BaseModel):
    device_id: str
    device_token: str
