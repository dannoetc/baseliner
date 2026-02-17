from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status

from .config import Settings


def _settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def require_admin_key(
    request: Request, settings: Settings = Depends(_settings_dep)
) -> None:
    key = request.headers.get("X-Control-Admin-Key")
    if not key or key != settings.control_admin_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid control admin key",
        )
