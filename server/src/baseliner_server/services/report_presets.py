from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from baseliner_server.db.models import ReportPreset
from baseliner_server.schemas.report_presets import (
    ReportPresetCreateRequest,
    ReportPresetListResponse,
    ReportPresetResponse,
    ReportPresetUpdateRequest,
)


def _serialize(row: ReportPreset) -> ReportPresetResponse:
    return ReportPresetResponse(
        preset_id=str(row.id),
        name=row.name,
        report_slug=row.report_slug,
        filters_json=dict(row.filters_json or {}),
        is_default=bool(row.is_default),
        created_by=row.created_by,
        updated_by=row.updated_by,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _clear_default(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    report_slug: str,
    exclude_id: uuid.UUID | None = None,
) -> None:
    rows = list(
        db.scalars(
            select(ReportPreset).where(
                ReportPreset.tenant_id == tenant_id,
                ReportPreset.report_slug == report_slug,
                ReportPreset.is_default.is_(True),
            )
        ).all()
    )
    for row in rows:
        if exclude_id is not None and row.id == exclude_id:
            continue
        row.is_default = False
        db.add(row)


def list_report_presets(
    db: Session,
    *,
    tenant_id: uuid.UUID,
) -> ReportPresetListResponse:
    rows = list(
        db.scalars(
            select(ReportPreset)
            .where(ReportPreset.tenant_id == tenant_id)
            .order_by(ReportPreset.is_default.desc(), ReportPreset.updated_at.desc())
        ).all()
    )
    return ReportPresetListResponse(items=[_serialize(row) for row in rows], total=len(rows))


def create_report_preset(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    actor: str,
    payload: ReportPresetCreateRequest,
) -> ReportPresetResponse:
    name = payload.name.strip()
    report_slug = payload.report_slug.strip()
    filters_json: dict[str, Any] = dict(payload.filters_json or {})
    if not name:
        raise ValueError("name is required")
    if not report_slug:
        raise ValueError("report_slug is required")
    if payload.is_default:
        _clear_default(db, tenant_id=tenant_id, report_slug=report_slug)
    row = ReportPreset(
        tenant_id=tenant_id,
        name=name,
        report_slug=report_slug,
        filters_json=filters_json,
        is_default=bool(payload.is_default),
        created_by=actor,
        updated_by=actor,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize(row)


def update_report_preset(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    preset_id: uuid.UUID,
    actor: str,
    payload: ReportPresetUpdateRequest,
) -> ReportPresetResponse:
    row = db.scalar(
        select(ReportPreset).where(
            ReportPreset.id == preset_id, ReportPreset.tenant_id == tenant_id
        )
    )
    if row is None:
        raise ValueError("preset not found")

    next_slug = row.report_slug
    if payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise ValueError("name is required")
        row.name = name
    if payload.report_slug is not None:
        report_slug = payload.report_slug.strip()
        if not report_slug:
            raise ValueError("report_slug is required")
        row.report_slug = report_slug
        next_slug = report_slug
    if payload.filters_json is not None:
        row.filters_json = dict(payload.filters_json)
    if payload.is_default is not None:
        row.is_default = bool(payload.is_default)
        if row.is_default:
            _clear_default(db, tenant_id=tenant_id, report_slug=next_slug, exclude_id=row.id)
    row.updated_by = actor
    db.add(row)
    db.commit()
    db.refresh(row)
    return _serialize(row)


def delete_report_preset(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    preset_id: uuid.UUID,
) -> None:
    row = db.scalar(
        select(ReportPreset).where(
            ReportPreset.id == preset_id, ReportPreset.tenant_id == tenant_id
        )
    )
    if row is None:
        raise ValueError("preset not found")
    db.delete(row)
    db.commit()
