from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


class ApiError(RuntimeError):
    pass


def _join_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def _request_json(
    *,
    base_url: str,
    path: str,
    method: str,
    headers: dict[str, str],
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = None
    req_headers = dict(headers)
    req_headers.setdefault("Accept", "application/json")
    req_headers.setdefault("User-Agent", "baseliner-software-validator/0.1.0")
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"

    req = Request(
        _join_url(base_url, path),
        method=method,
        headers=req_headers,
        data=data,
    )
    try:
        with urlopen(req, timeout=60) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise ApiError(f"{method} {path} failed: {exc.code} {raw}") from exc
    except Exception as exc:  # pragma: no cover - network failures
        raise ApiError(f"{method} {path} failed: {exc}") from exc


class ControlPlaneClient:
    def __init__(self, *, base_url: str, admin_key: str):
        self.base_url = base_url
        self.headers = {"X-Control-Admin-Key": admin_key}

    def get_software_item(self, item_id: str) -> dict[str, Any]:
        path = f"/library/software/{quote(item_id)}"
        return _request_json(
            base_url=self.base_url,
            path=path,
            method="GET",
            headers=self.headers,
        )

    def list_software_items(self) -> list[dict[str, Any]]:
        data = _request_json(
            base_url=self.base_url,
            path="/library/software",
            method="GET",
            headers=self.headers,
        )
        if isinstance(data, list):
            return data
        return []

    def create_software_item(
        self,
        *,
        name: str,
        support_tier: str,
        description: str | None,
        tags: list[str],
        version: str,
        status: str,
        source_type: str,
        winget_id: str,
        definition_json: dict[str, Any],
    ) -> dict[str, Any]:
        payload = {
            "name": name,
            "supportTier": support_tier,
            "description": description,
            "deprecated": False,
            "tags": tags,
            "version": version,
            "status": status,
            "sourceType": source_type,
            "wingetId": winget_id,
            "definitionJson": definition_json,
        }
        return _request_json(
            base_url=self.base_url,
            path="/library/software",
            method="POST",
            headers=self.headers,
            payload=payload,
        )

    def create_software_version(
        self,
        *,
        item_id: str,
        version: str,
        status: str,
        source_type: str,
        winget_id: str,
        definition_json: dict[str, Any],
    ) -> dict[str, Any]:
        payload = {
            "version": version,
            "status": status,
            "sourceType": source_type,
            "wingetId": winget_id,
            "definitionJson": definition_json,
        }
        return _request_json(
            base_url=self.base_url,
            path=f"/library/software/{quote(item_id)}/versions",
            method="POST",
            headers=self.headers,
            payload=payload,
        )

    def get_software_validation(self, *, item_id: str, version: str) -> dict[str, Any]:
        return _request_json(
            base_url=self.base_url,
            path=f"/library/software/{quote(item_id)}/versions/{quote(version)}/validation",
            method="GET",
            headers=self.headers,
        )

    def update_validation(
        self,
        *,
        item_id: str,
        version: str,
        status: str,
        validation_profile: str | None = None,
        decision_summary: str | None = None,
        reason: str | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"status": status}
        if validation_profile is not None:
            payload["validationProfile"] = validation_profile
        if decision_summary is not None:
            payload["decisionSummary"] = decision_summary
        if reason is not None:
            payload["reason"] = reason
        if correlation_id is not None:
            payload["correlationId"] = correlation_id
        path = f"/library/software/{quote(item_id)}/versions/{quote(version)}/validation"
        return _request_json(
            base_url=self.base_url,
            path=path,
            method="PUT",
            headers=self.headers,
            payload=payload,
        )

    def add_validation_evidence(
        self,
        *,
        item_id: str,
        version: str,
        signal_key: str,
        signal_value: Any,
        signal_level: str,
        source: str,
        collected_at: str,
    ) -> dict[str, Any]:
        payload = {
            "signalKey": signal_key,
            "signalValue": signal_value,
            "signalLevel": signal_level,
            "source": source,
            "collectedAt": collected_at,
        }
        path = f"/library/software/{quote(item_id)}/versions/{quote(version)}/validation/evidence"
        return _request_json(
            base_url=self.base_url,
            path=path,
            method="POST",
            headers=self.headers,
            payload=payload,
        )

    def get_publish_preflight(self, revision: str) -> dict[str, Any]:
        path = f"/feed/revisions/{quote(revision)}/preflight"
        return _request_json(
            base_url=self.base_url,
            path=path,
            method="GET",
            headers=self.headers,
        )


class TenantClient:
    def __init__(self, *, base_url: str, admin_key: str):
        self.base_url = base_url
        self.headers = {"X-Admin-Key": admin_key}

    def feed_status(self) -> dict[str, Any]:
        return _request_json(
            base_url=self.base_url,
            path="/api/v1/admin/feed/status",
            method="GET",
            headers=self.headers,
        )

    def feed_sync_now(self) -> dict[str, Any]:
        return _request_json(
            base_url=self.base_url,
            path="/api/v1/admin/feed/sync-now",
            method="POST",
            headers=self.headers,
            payload={},
        )

    def software_item(self, item_id: str) -> dict[str, Any]:
        path = f"/api/v1/admin/software-library/{quote(item_id)}"
        return _request_json(
            base_url=self.base_url,
            path=path,
            method="GET",
            headers=self.headers,
        )
