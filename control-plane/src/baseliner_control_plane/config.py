from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    control_admin_key: str
    app_name: str
    environment: str
    region: str
    base_domain: str
    database_url: str
    cors_origins: tuple[str, ...]
    api_tokens_enabled: bool


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_settings() -> Settings:
    origins = tuple(
        origin.strip()
        for origin in os.getenv("CONTROL_CORS_ORIGINS", "http://localhost:5174").split(",")
        if origin.strip()
    )
    return Settings(
        control_admin_key=os.getenv("CONTROL_ADMIN_KEY", "change-me-control"),
        app_name=os.getenv("CONTROL_APP_NAME", "Baseliner Control Plane"),
        environment=os.getenv("CONTROL_ENVIRONMENT", "production"),
        region=os.getenv("CONTROL_REGION", "us-east-1"),
        base_domain=os.getenv("CONTROL_BASE_DOMAIN", "baseliner.online"),
        database_url=os.getenv("CONTROL_DATABASE_URL", "sqlite:///./control-plane.db"),
        cors_origins=origins,
        api_tokens_enabled=_as_bool(os.getenv("CONTROL_API_TOKENS", "false")),
    )
