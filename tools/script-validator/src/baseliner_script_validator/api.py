from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .models import PublishResult, ScriptCatalogEntry


class ScriptLibraryClient:
    def __init__(self, *, base_url: str, admin_key: str, tenant_id: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.admin_key = admin_key
        self.tenant_id = tenant_id

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            method=method.upper(),
            data=body,
            headers={
                "X-Admin-Key": self.admin_key,
                "Content-Type": "application/json",
                **({"X-Tenant-ID": self.tenant_id} if self.tenant_id else {}),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read().decode("utf-8")
                if not data.strip():
                    return {}
                parsed = json.loads(data)
                return parsed if isinstance(parsed, dict) else {"raw": parsed}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"{method} {path} failed: HTTP {exc.code} {detail}") from exc

    def list_script_items(self, *, scope: str = "global", limit: int = 500) -> list[dict[str, Any]]:
        q = urllib.parse.urlencode({"scope": scope, "limit": limit, "offset": 0})
        data = self._request("GET", f"/api/v1/admin/script-library?{q}")
        items = data.get("items")
        return items if isinstance(items, list) else []

    def create_script_item(
        self, *, entry: ScriptCatalogEntry, body: str, scope: str
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/admin/script-library",
            payload={
                "name": entry.display_name,
                "description": entry.purpose,
                "language": "powershell",
                "body": body,
                "scope": scope,
                "support_tier": entry.support_tier,
                "active": True,
                "message": "Created by baseliner-script-validator",
            },
        )

    def create_version(
        self, *, item_id: str, content: str, feed_channel: str = "stable"
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/admin/script-library/{item_id}/versions",
            payload={
                "content": content,
                "message": "Published by baseliner-script-validator",
                "feed_channel": feed_channel,
            },
        )

    def publish_version(self, *, version_id: str) -> dict[str, Any]:
        return self._request(
            "POST", f"/api/v1/admin/script-library/versions/{version_id}/publish", payload={}
        )


def publish_script_entry(
    *,
    client: ScriptLibraryClient,
    entry: ScriptCatalogEntry,
    script_body: str,
    dry_run: bool,
) -> PublishResult:
    actions: list[str] = []
    item_id: str | None = None
    version_id: str | None = None

    existing = client.list_script_items(scope="global")
    for item in existing:
        if str(item.get("name") or "").strip() == entry.display_name:
            item_id = str(item.get("id") or "")
            break

    if not item_id:
        actions.append("create_item")
    else:
        actions.append("use_existing_item")

    if dry_run:
        actions.extend(["create_version", "publish_version"])
        return PublishResult(
            script_id=entry.id,
            item_id=item_id,
            version_id=None,
            published=False,
            dry_run=True,
            actions=actions,
        )

    if not item_id:
        created = client.create_script_item(entry=entry, body=script_body, scope="global")
        item = created.get("item") if isinstance(created.get("item"), dict) else {}
        item_id = str(item.get("id") or "")
        if not item_id:
            raise RuntimeError(f"{entry.id}: create script item did not return item.id")

    version = client.create_version(item_id=item_id, content=script_body)
    version_data = version.get("version") if isinstance(version.get("version"), dict) else {}
    version_id = str(version_data.get("id") or "")
    if not version_id:
        raise RuntimeError(f"{entry.id}: create version did not return version.id")
    actions.append("create_version")

    client.publish_version(version_id=version_id)
    actions.append("publish_version")

    return PublishResult(
        script_id=entry.id,
        item_id=item_id,
        version_id=version_id,
        published=True,
        dry_run=False,
        actions=actions,
    )
