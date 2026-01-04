from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping

import httpx


class ApiError(RuntimeError):
    def __init__(self, status_code: int, detail: Any):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"HTTP {status_code}: {detail}")


@dataclass(frozen=True)
class ClientConfig:
    server: str
    admin_key: str
    timeout_s: float = 15.0
    tenant_id: str | None = None


class BaselinerAdminClient:
    def __init__(
        self,
        cfg: ClientConfig | None = None,
        *,
        # Back-compat for older call sites.
        base_url: str | None = None,
        admin_key: str | None = None,
        timeout_s: float = 15.0,
        tenant_id: str | None = None,
    ):
        if cfg is None:
            cfg = ClientConfig(
                server=str(base_url or ""),
                admin_key=str(admin_key or ""),
                timeout_s=float(timeout_s),
                tenant_id=tenant_id,
            )

        server = (cfg.server or "").rstrip("/")
        if not server:
            raise ValueError("server is required")
        if not cfg.admin_key:
            raise ValueError("admin_key is required")

        self.cfg = cfg
        headers = {
            "X-Admin-Key": cfg.admin_key,
            "Accept": "application/json",
            "User-Agent": "baseliner-admin-cli",
        }
        if cfg.tenant_id:
            headers["X-Tenant-ID"] = cfg.tenant_id

        self._client = httpx.Client(
            base_url=server,
            timeout=cfg.timeout_s,
            headers=headers,
        )

    def close(self) -> None:
        self._client.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Any | None = None,
    ) -> Any:
        r = self._client.request(method, path, params=params, json=json_body)
        if r.status_code >= 400:
            try:
                detail: Any = r.json()
            except Exception:
                detail = r.text
            raise ApiError(r.status_code, detail)

        if r.status_code == 204:
            return None

        try:
            return r.json()
        except json.JSONDecodeError:
            return r.text

    @staticmethod
    def pretty_json(obj: Any) -> str:
        return json.dumps(obj, indent=2, sort_keys=True, default=str)

    # ---- Admin helpers ----

    def devices_list(
        self, *, limit: int = 50, offset: int = 0, include_deleted: bool = False
    ) -> Any:
        return self.request(
            "GET",
            "/api/v1/admin/devices",
            params={
                "limit": int(limit),
                "offset": int(offset),
                "include_deleted": str(bool(include_deleted)).lower(),
            },
        )

    def devices_debug(self, device_id: str) -> Any:
        return self.request("GET", f"/api/v1/admin/devices/{device_id}/debug")

    def devices_delete(self, device_id: str, *, reason: str | None = None) -> Any:
        params: dict[str, Any] = {}
        if reason:
            params["reason"] = reason
        return self.request("DELETE", f"/api/v1/admin/devices/{device_id}", params=params)

    def devices_restore(self, device_id: str) -> Any:
        return self.request("POST", f"/api/v1/admin/devices/{device_id}/restore")

    def devices_revoke_token(self, device_id: str) -> Any:
        return self.request("POST", f"/api/v1/admin/devices/{device_id}/revoke-token")

    def device_tokens(self, device_id: str, *, limit: int = 50, offset: int = 0) -> Any:
        return self.request(
            "GET",
            f"/api/v1/admin/devices/{device_id}/tokens",
            params={"limit": int(limit), "offset": int(offset)},
        )

    def device_revoke_token_entry(self, device_id: str, token_id: str) -> Any:
        return self.request("POST", f"/api/v1/admin/devices/{device_id}/tokens/{token_id}/revoke")

    def device_assignments_list(self, device_id: str) -> Any:
        return self.request("GET", f"/api/v1/admin/devices/{device_id}/assignments")

    def device_assignments_clear(self, device_id: str) -> Any:
        return self.request("DELETE", f"/api/v1/admin/devices/{device_id}/assignments")

    def device_assignment_remove(self, device_id: str, policy_id: str) -> Any:
        return self.request(
            "DELETE",
            f"/api/v1/admin/devices/{device_id}/assignments/{policy_id}",
        )

    def device_groups_list(self, tenant_id: str) -> Any:
        return self.request("GET", f"/api/v1/tenants/{tenant_id}/device-groups")

    def device_groups_create(
        self, tenant_id: str, *, name: str, description: str | None = None, active: bool = True
    ) -> Any:
        payload = {"name": name, "description": description, "active": bool(active)}
        return self.request("POST", f"/api/v1/tenants/{tenant_id}/device-groups", json_body=payload)

    def device_groups_get(self, tenant_id: str, group_id: str) -> Any:
        return self.request("GET", f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}")

    def device_groups_update(
        self,
        tenant_id: str,
        group_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        active: bool | None = None,
    ) -> Any:
        payload: dict[str, Any] = {}
        if name is not None:
            payload["name"] = name
        if description is not None:
            payload["description"] = description
        if active is not None:
            payload["active"] = bool(active)
        return self.request(
            "PATCH",
            f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}",
            json_body=payload,
        )

    def device_group_memberships_list(self, tenant_id: str, group_id: str) -> Any:
        return self.request(
            "GET", f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships"
        )

    def device_group_memberships_add(
        self, tenant_id: str, group_id: str, device_ids: list[str]
    ) -> Any:
        payload = {"device_ids": device_ids}
        return self.request(
            "POST",
            f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships",
            json_body=payload,
        )

    def device_group_membership_remove(self, tenant_id: str, group_id: str, device_id: str) -> Any:
        return self.request(
            "DELETE",
            f"/api/v1/tenants/{tenant_id}/device-groups/{group_id}/memberships/{device_id}",
        )

    def assignment_set(
        self,
        *,
        device_id: str,
        policy_name: str,
        priority: int,
        mode: str = "enforce",
    ) -> Any:
        payload = {
            "device_id": device_id,
            "policy_name": policy_name,
            "priority": int(priority),
            "mode": mode,
        }
        return self.request("POST", "/api/v1/admin/assign-policy", json_body=payload)

    def policy_assign_target(
        self,
        *,
        tenant_id: str,
        policy_name: str,
        priority: int = 50,
        mode: str = "enforce",
        active: bool = True,
        device_key: str | None = None,
        group_id: str | None = None,
    ) -> Any:
        if bool(device_key) == bool(group_id):
            raise ValueError("Exactly one of device_key or group_id is required")
        payload: dict[str, Any] = {
            "tenant_id": tenant_id,
            "policy_name": policy_name,
            "priority": int(priority),
            "active": bool(active),
            "mode": mode,
            "device_key": device_key,
            "group_id": group_id,
        }
        return self.request("POST", "/api/v1/assign-policy-target", json_body=payload)

    def policies_list(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        include_inactive: bool = False,
        q: str | None = None,
    ) -> Any:
        params: dict[str, Any] = {"limit": int(limit), "offset": int(offset)}
        if include_inactive:
            params["include_inactive"] = True
        if q:
            params["q"] = q
        return self.request("GET", "/api/v1/admin/policies", params=params)

    def policies_show(self, policy_id: str) -> Any:
        return self.request("GET", f"/api/v1/admin/policies/{policy_id}")

    def policies_upsert(self, payload: Mapping[str, Any]) -> Any:
        return self.request("POST", "/api/v1/admin/policies", json_body=dict(payload))

    def runs_list(self, *, limit: int = 50, offset: int = 0, device_id: str | None = None) -> Any:
        params: dict[str, Any] = {"limit": int(limit), "offset": int(offset)}
        if device_id:
            params["device_id"] = device_id
        return self.request("GET", "/api/v1/admin/runs", params=params)

    def runs_show(self, run_id: str) -> Any:
        return self.request("GET", f"/api/v1/admin/runs/{run_id}")

    def audit_list(
        self,
        *,
        limit: int = 100,
        cursor: str | None = None,
        action: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
    ) -> Any:
        params: dict[str, Any] = {"limit": int(limit)}
        if cursor:
            params["cursor"] = cursor
        if action:
            params["action"] = action
        if target_type:
            params["target_type"] = target_type
        if target_id:
            params["target_id"] = target_id
        return self.request("GET", "/api/v1/admin/audit", params=params)

    # ---- Admin key helpers ----

    def admin_keys_list(self, *, limit: int = 50, offset: int = 0) -> Any:
        return self.request(
            "GET",
            "/api/v1/admin/admin-keys",
            params={"limit": int(limit), "offset": int(offset)},
        )

    def admin_keys_revoke(self, key_id: str) -> Any:
        return self.request("POST", f"/api/v1/admin/admin-keys/{key_id}/revoke")

    def admin_keys_create(
        self,
        *,
        tenant_id: str | None = None,
        scope: str = "tenant_admin",
        note: str | None = None,
    ) -> Any:
        payload: dict[str, Any] = {"scope": scope, "note": note}
        if tenant_id:
            payload["tenant_id"] = tenant_id
        return self.request("POST", "/api/v1/admin/admin-keys", json_body=payload)

    # ---- Enroll token helpers ----

    def enroll_tokens_create(
        self,
        *,
        note: str | None = None,
        expires_in: int | None = None,
        expires_at: str | None = None,
    ) -> Any:
        payload: dict[str, Any] = {"note": note}
        if expires_in is not None:
            payload["expires_in_seconds"] = expires_in
        if expires_at is not None:
            payload["expires_at"] = expires_at
        return self.request("POST", "/api/v1/admin/enroll-tokens", json_body=payload)

    def enroll_tokens_list(
        self, *, status: str | None = None, limit: int = 50, offset: int = 0
    ) -> Any:
        params: dict[str, Any] = {"limit": int(limit), "offset": int(offset)}
        if status:
            params["status"] = status
        return self.request("GET", "/api/v1/admin/enroll-tokens", params=params)

    # ---- Device group helpers ----

    def device_groups_list(self, tenant_id: str | None = None) -> Any:
        tenant = tenant_id or self.cfg.tenant_id
        if not tenant:
            raise ValueError("tenant_id is required")
        return self.request("GET", f"/api/v1/tenants/{tenant}/device-groups")

    def device_groups_create(
        self,
        *,
        tenant_id: str | None = None,
        name: str,
        description: str | None = None,
        active: bool | None = None,
    ) -> Any:
        tenant = tenant_id or self.cfg.tenant_id
        if not tenant:
            raise ValueError("tenant_id is required")
        payload: dict[str, Any] = {"name": name, "description": description}
        if active is not None:
            payload["active"] = bool(active)
        return self.request("POST", f"/api/v1/tenants/{tenant}/device-groups", json_body=payload)

    def device_groups_get(self, *, tenant_id: str | None = None, group_id: str) -> Any:
        tenant = tenant_id or self.cfg.tenant_id
        if not tenant:
            raise ValueError("tenant_id is required")
        return self.request("GET", f"/api/v1/tenants/{tenant}/device-groups/{group_id}")

    def device_groups_update(
        self,
        *,
        tenant_id: str | None = None,
        group_id: str,
        name: str | None = None,
        description: str | None = None,
        active: bool | None = None,
    ) -> Any:
        tenant = tenant_id or self.cfg.tenant_id
        if not tenant:
            raise ValueError("tenant_id is required")
        payload: dict[str, Any] = {}
        if name is not None:
            payload["name"] = name
        if description is not None:
            payload["description"] = description
        if active is not None:
            payload["active"] = bool(active)
        return self.request(
            "PATCH", f"/api/v1/tenants/{tenant}/device-groups/{group_id}", json_body=payload
        )

    def device_group_memberships_list(self, *, tenant_id: str | None = None, group_id: str) -> Any:
        tenant = tenant_id or self.cfg.tenant_id
        if not tenant:
            raise ValueError("tenant_id is required")
        return self.request("GET", f"/api/v1/tenants/{tenant}/device-groups/{group_id}/memberships")

    def device_group_memberships_add(
        self, *, tenant_id: str | None = None, group_id: str, device_ids: list[str]
    ) -> Any:
        tenant = tenant_id or self.cfg.tenant_id
        if not tenant:
            raise ValueError("tenant_id is required")
        return self.request(
            "POST",
            f"/api/v1/tenants/{tenant}/device-groups/{group_id}/memberships",
            json_body={"device_ids": list(device_ids)},
        )

    def device_group_membership_remove(
        self, *, tenant_id: str | None = None, group_id: str, device_id: str
    ) -> Any:
        tenant = tenant_id or self.cfg.tenant_id
        if not tenant:
            raise ValueError("tenant_id is required")
        return self.request(
            "DELETE",
            f"/api/v1/tenants/{tenant}/device-groups/{group_id}/memberships/{device_id}",
        )

    def policy_assign_target(self, payload: Mapping[str, Any]) -> Any:
        return self.request("POST", "/api/v1/admin/assign-policy-target", json_body=dict(payload))

    def enroll_tokens_revoke(self, token_id: str) -> Any:
        return self.request("POST", f"/api/v1/admin/enroll-tokens/{token_id}/revoke", json_body={})
