from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Callable, TypeVar

from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from baseliner_server.core.config import settings
from baseliner_server.db.models import ReportCacheEntry

T = TypeVar("T", bound=BaseModel)


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _normalized_filters(filters: dict) -> dict:
    return json.loads(json.dumps(filters or {}, sort_keys=True, default=str))


def build_report_cache_key(*, family: str, filters: dict) -> str:
    normalized = _normalized_filters(filters)
    digest = hashlib.sha256(
        json.dumps(
            {"family": family, "filters": normalized}, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()
    return f"{family}:{digest}"


def get_cached_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    family: str,
    report_key: str,
    response_model: type[T],
) -> T | None:
    now = _utc_now()
    entry = db.scalar(
        select(ReportCacheEntry).where(
            ReportCacheEntry.tenant_id == tenant_id,
            ReportCacheEntry.report_family == family,
            ReportCacheEntry.report_key == report_key,
            ReportCacheEntry.expires_at > now,
        )
    )
    if entry is None or not isinstance(entry.payload_json, dict):
        return None
    payload = dict(entry.payload_json)
    payload["snapshot_source"] = "cached"
    payload["freshness_state"] = "fresh"
    if entry.data_as_of is not None:
        payload["data_as_of"] = entry.data_as_of
    payload["generated_at"] = entry.generated_at
    return response_model.model_validate(payload)


def store_cached_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    family: str,
    report_key: str,
    filters: dict,
    payload: BaseModel,
) -> None:
    now = _utc_now()
    expires_at = now + timedelta(seconds=max(30, int(settings.report_cache_ttl_seconds)))
    entry = db.scalar(
        select(ReportCacheEntry).where(
            ReportCacheEntry.tenant_id == tenant_id,
            ReportCacheEntry.report_key == report_key,
        )
    )
    if entry is None:
        entry = ReportCacheEntry(
            tenant_id=tenant_id,
            report_family=family,
            report_key=report_key,
            filters_json=_normalized_filters(filters),
            payload_json=payload.model_dump(mode="json"),
            data_as_of=getattr(payload, "data_as_of", None),
            generated_at=getattr(payload, "generated_at", now) or now,
            expires_at=expires_at,
        )
        db.add(entry)
    else:
        entry.report_family = family
        entry.filters_json = _normalized_filters(filters)
        entry.payload_json = payload.model_dump(mode="json")
        entry.data_as_of = getattr(payload, "data_as_of", None)
        entry.generated_at = getattr(payload, "generated_at", now) or now
        entry.expires_at = expires_at
        db.add(entry)
    db.commit()


def get_or_materialize_report(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    family: str,
    filters: dict,
    response_model: type[T],
    build: Callable[[], T],
) -> T:
    report_key = build_report_cache_key(family=family, filters=filters)
    cached = get_cached_report(
        db,
        tenant_id=tenant_id,
        family=family,
        report_key=report_key,
        response_model=response_model,
    )
    if cached is not None:
        return cached
    payload = build()
    store_cached_report(
        db,
        tenant_id=tenant_id,
        family=family,
        report_key=report_key,
        filters=filters,
        payload=payload,
    )
    return payload


def invalidate_cached_reports(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    families: list[str] | None = None,
) -> int:
    stmt = delete(ReportCacheEntry).where(ReportCacheEntry.tenant_id == tenant_id)
    if families:
        stmt = stmt.where(ReportCacheEntry.report_family.in_(families))
    result = db.execute(stmt)
    db.commit()
    return int(result.rowcount or 0)
