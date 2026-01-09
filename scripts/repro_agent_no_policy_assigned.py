#!/usr/bin/env python3
"""Repro script for agent reporting no_policy_assigned despite admin assignments."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

BASE_URL = os.environ.get("BASELINER_BASE_URL", "http://127.0.0.1:8000")
ADMIN_KEY = os.environ.get("BASELINER_ADMIN_KEY", "test-admin-key")
TOKEN_PEPPER = os.environ.get("BASELINER_TOKEN_PEPPER", "testpepper")
DB_PATH = os.environ.get("BASELINER_DB_PATH", "./baseliner_local.db")
TENANT_NAME = os.environ.get("BASELINER_TENANT_NAME", "Repro Tenant")
DEVICE_KEY = os.environ.get("BASELINER_DEVICE_KEY", "GRWD-MGMT")
POLICY_NAME = os.environ.get("BASELINER_POLICY_NAME", "Test Policy")


@dataclass
class ApiResponse:
    status_code: int
    data: Any
    headers: dict[str, str]


class ApiClient:
    def __init__(self, base_url: str, headers: dict[str, str] | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = headers or {}
        self.client = httpx.Client(base_url=self.base_url, timeout=20.0)

    def request(self, method: str, path: str, **kwargs) -> ApiResponse:
        headers = dict(self.headers)
        extra_headers = kwargs.pop("headers", None)
        if extra_headers:
            headers.update(extra_headers)
        resp = self.client.request(method, path, headers=headers, **kwargs)
        data: Any = None
        if resp.content:
            try:
                data = resp.json()
            except Exception:
                data = resp.text
        return ApiResponse(status_code=resp.status_code, data=data, headers=dict(resp.headers))

    def get(self, path: str, **kwargs) -> ApiResponse:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs) -> ApiResponse:
        return self.request("POST", path, **kwargs)

    def close(self) -> None:
        self.client.close()


def die(msg: str) -> None:
    print(f"ERROR: {msg}")
    sys.exit(1)


def assert_status(resp: ApiResponse, expected: set[int]) -> None:
    if resp.status_code not in expected:
        die(f"HTTP {resp.status_code} for response: {resp.data}")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_token(token: str) -> str:
    msg = (TOKEN_PEPPER + token).encode("utf-8")
    return hashlib.sha256(msg).hexdigest()


def connect_db() -> sqlite3.Connection:
    if not os.path.exists(DB_PATH):
        die(f"SQLite DB not found at {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def wait_for_server() -> None:
    base = ApiClient(BASE_URL)
    last_err: Exception | None = None
    for _ in range(15):
        try:
            resp = base.get("/openapi.json")
            if resp.status_code == 200:
                base.close()
                return
        except Exception as exc:
            last_err = exc
        time.sleep(0.5)
    base.close()
    if last_err:
        die(f"Server not reachable: {last_err}")
    die("Server not reachable")


def get_or_create_tenant(admin: ApiClient) -> dict[str, Any]:
    resp = admin.get("/api/v1/admin/tenants")
    assert_status(resp, {200})
    tenants = resp.data.get("items") or []
    for t in tenants:
        if t.get("name") == TENANT_NAME:
            return t

    create_resp = admin.post(
        "/api/v1/admin/tenants",
        json={"name": TENANT_NAME, "is_active": True},
    )
    assert_status(create_resp, {200})
    return create_resp.data["tenant"]


def issue_tenant_admin_key(admin: ApiClient, tenant_id: str) -> str:
    resp = admin.post(
        f"/api/v1/admin/tenants/{tenant_id}/admin-keys",
        json={"scope": "tenant_admin", "note": "repro script"},
    )
    assert_status(resp, {200})
    return resp.data["admin_key"]


def create_enroll_token(tenant_admin: ApiClient, tenant_id: str) -> str:
    resp = tenant_admin.post(
        "/api/v1/admin/enroll-tokens",
        json={"ttl_seconds": 3600, "note": "repro"},
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(resp, {200})
    return resp.data["enroll_token"]


def enroll_device(tenant_id: str, enroll_token: str) -> dict[str, str]:
    client = ApiClient(BASE_URL)
    resp = client.post(
        "/api/v1/enroll",
        json={
            "enroll_token": enroll_token,
            "device_key": DEVICE_KEY,
            "hostname": "repro-host",
            "os": "windows",
            "os_version": "11",
            "arch": "amd64",
            "agent_version": "repro",
            "tags": {"repro": True},
        },
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(resp, {200})
    client.close()
    return {"device_id": resp.data["device_id"], "device_token": resp.data["device_token"]}


def upsert_policy(tenant_admin: ApiClient, tenant_id: str) -> str:
    resp = tenant_admin.post(
        "/api/v1/admin/policies",
        json={
            "name": POLICY_NAME,
            "description": "Repro policy",
            "schema_version": "1.0",
            "is_active": True,
            "document": {
                "resources": [
                    {
                        "type": "script.powershell",
                        "id": "repro-script",
                        "script": "Write-Output 'hello'",
                    }
                ]
            },
        },
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(resp, {200})
    return resp.data["policy_id"]


def assign_policy_to_device(
    tenant_admin: ApiClient,
    tenant_id: str,
    device_id: str,
) -> None:
    resp = tenant_admin.post(
        "/api/v1/admin/assign-policy",
        json={
            "device_id": device_id,
            "policy_name": POLICY_NAME,
            "mode": "enforce",
            "priority": 50,
        },
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(resp, {200})


def verify_admin_debug(tenant_admin: ApiClient, tenant_id: str, device_id: str) -> dict[str, Any]:
    devices_resp = tenant_admin.get(
        "/api/v1/admin/devices",
        params={"limit": 500},
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(devices_resp, {200})

    assignments_resp = tenant_admin.get(
        f"/api/v1/admin/devices/{device_id}/assignments",
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(assignments_resp, {200})

    debug_resp = tenant_admin.get(
        f"/api/v1/admin/devices/{device_id}/debug",
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(debug_resp, {200})

    sources = (
        debug_resp.data.get("effective_policy", {})
        .get("sources", [])
        or []
    )
    if not any(s.get("policy_name") == POLICY_NAME for s in sources):
        die(f"Admin debug did not show policy assignment sources: {sources}")

    return {
        "devices": devices_resp.data,
        "assignments": assignments_resp.data,
        "debug": debug_resp.data,
    }


def fetch_agent_policy(device_token: str) -> dict[str, Any]:
    agent = ApiClient(BASE_URL, headers={"Authorization": f"Bearer {device_token}"})
    resp = agent.get("/api/v1/device/policy")
    assert_status(resp, {200, 304})
    data = resp.data if resp.status_code == 200 else {}
    agent.close()
    return {"status": resp.status_code, "data": data, "headers": resp.headers}


def submit_agent_report(device_token: str, policy_snapshot: dict[str, Any], summary: dict[str, Any]):
    agent = ApiClient(BASE_URL, headers={"Authorization": f"Bearer {device_token}"})
    resp = agent.post(
        "/api/v1/device/reports",
        json={
            "started_at": now_iso(),
            "ended_at": now_iso(),
            "status": "succeeded",
            "agent_version": "repro",
            "run_kind": "apply",
            "effective_policy_hash": policy_snapshot.get("effective_policy_hash"),
            "policy_snapshot": policy_snapshot,
            "summary": summary,
            "items": [],
            "logs": [],
        },
    )
    assert_status(resp, {200})
    agent.close()
    return resp.data


def fetch_last_run(tenant_admin: ApiClient, tenant_id: str, device_id: str) -> dict[str, Any]:
    resp = tenant_admin.get(
        f"/api/v1/admin/devices/{device_id}/runs",
        params={"limit": 1},
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(resp, {200})
    items = resp.data.get("items") or []
    return items[0] if items else {}


def db_snapshot(device_id: str, device_token: str) -> dict[str, Any]:
    conn = connect_db()
    cur = conn.cursor()
    cur.execute("SELECT id, tenant_id, device_key FROM devices WHERE id = ?", (device_id,))
    device_row = cur.fetchone()

    token_hash = hash_token(device_token)
    cur.execute(
        "SELECT id, tenant_id, device_id, token_hash FROM device_auth_tokens WHERE token_hash = ?",
        (token_hash,),
    )
    token_row = cur.fetchone()

    cur.execute(
        "SELECT id, tenant_id, device_id, policy_id, priority, active FROM policy_assignments WHERE device_id = ?",
        (device_id,),
    )
    assignment_rows = cur.fetchall()

    conn.close()

    return {
        "device": dict(device_row) if device_row else None,
        "token": dict(token_row) if token_row else None,
        "assignments": [dict(r) for r in assignment_rows],
    }


def main() -> None:
    print("== Repro: agent no_policy_assigned despite admin assignment ==")

    wait_for_server()

    admin = ApiClient(BASE_URL, headers={"X-Admin-Key": ADMIN_KEY})
    tenant = get_or_create_tenant(admin)
    tenant_id = tenant["id"]
    print(f"Tenant: {tenant_id} ({tenant['name']})")

    tenant_admin_key = issue_tenant_admin_key(admin, tenant_id)
    tenant_admin = ApiClient(BASE_URL, headers={"X-Admin-Key": tenant_admin_key})

    enroll_token = create_enroll_token(tenant_admin, tenant_id)
    enroll_info = enroll_device(tenant_id, enroll_token)
    device_id = enroll_info["device_id"]
    device_token = enroll_info["device_token"]
    print(f"Device enrolled: device_id={device_id} device_key={DEVICE_KEY}")

    policy_id = upsert_policy(tenant_admin, tenant_id)
    assign_policy_to_device(tenant_admin, tenant_id, device_id)

    admin_views = verify_admin_debug(tenant_admin, tenant_id, device_id)

    agent_policy = fetch_agent_policy(device_token)
    policy_data = agent_policy.get("data") or {}

    policy_snapshot = {
        "policy_id": policy_data.get("policy_id"),
        "policy_name": policy_data.get("policy_name"),
        "schema_version": policy_data.get("schema_version"),
        "effective_policy_hash": policy_data.get("effective_policy_hash"),
    }

    no_policy_assigned = (
        not policy_data.get("policy_id")
        and not policy_data.get("policy_name")
        and not (policy_data.get("sources") or [])
        and not (policy_data.get("document") or {}).get("resources")
    )

    summary = {
        "reason": "no_policy_assigned" if no_policy_assigned else "policy_applied",
        "no_policy_assigned": bool(no_policy_assigned),
    }

    report_resp = submit_agent_report(device_token, policy_snapshot, summary)
    last_run = fetch_last_run(tenant_admin, tenant_id, device_id)

    db_info = db_snapshot(device_id, device_token)

    print("\n== Admin verification ==")
    print(
        json.dumps(
            {
                "devices_count": len((admin_views.get("devices") or {}).get("items") or []),
                "assignments": admin_views.get("assignments"),
                "effective_policy_sources": (admin_views.get("debug") or {})
                .get("effective_policy", {})
                .get("sources"),
            },
            indent=2,
        )
    )

    print("\n== Agent policy response ==")
    print(json.dumps(agent_policy, indent=2))

    print("\n== Agent report / last run ==")
    print(json.dumps({"report": report_resp, "last_run": last_run}, indent=2))

    print("\n== DB snapshot ==")
    print(json.dumps(db_info, indent=2, default=str))

    print("\n== Context summary ==")
    print(
        json.dumps(
            {
                "tenant_id": tenant_id,
                "device_id": device_id,
                "device_key": DEVICE_KEY,
                "db_device_tenant_id": (db_info.get("device") or {}).get("tenant_id"),
                "db_token_tenant_id": (db_info.get("token") or {}).get("tenant_id"),
                "db_assignments": db_info.get("assignments"),
                "admin_tenant_context": tenant_id,
                "agent_token_tenant_context": (db_info.get("token") or {}).get("tenant_id"),
            },
            indent=2,
            default=str,
        )
    )


if __name__ == "__main__":
    main()
