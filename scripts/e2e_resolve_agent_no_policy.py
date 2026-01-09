#!/usr/bin/env python3
"""End-to-end repro + verification for agent no_policy_assigned bug."""

from __future__ import annotations

import argparse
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
TENANT_NAME = os.environ.get("BASELINER_TENANT_NAME", "Codex Tenant")
DEVICE_KEY = os.environ.get("BASELINER_DEVICE_KEY", "GRWD-MGMT-TEST")
POLICY_NAME = os.environ.get("BASELINER_POLICY_NAME", "Test Policy Codex")
BACKFILL_SQL = os.environ.get("BASELINER_BACKFILL_SQL", "scripts/fix_backfill_tenants.sql")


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


def apply_backfill_sql() -> None:
    if not os.path.exists(BACKFILL_SQL):
        die(f"Backfill SQL not found at {BACKFILL_SQL}")
    conn = connect_db()
    with open(BACKFILL_SQL, "r", encoding="utf-8") as handle:
        conn.executescript(handle.read())
    conn.commit()
    conn.close()


def wait_for_server() -> None:
    base = ApiClient(BASE_URL)
    last_err: Exception | None = None
    for _ in range(20):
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
        json={"scope": "tenant_admin", "note": "e2e resolve"},
    )
    assert_status(resp, {200})
    return resp.data["admin_key"]


def create_enroll_token(tenant_admin: ApiClient, tenant_id: str) -> str:
    resp = tenant_admin.post(
        "/api/v1/admin/enroll-tokens",
        json={"ttl_seconds": 3600, "note": "e2e"},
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
            "hostname": DEVICE_KEY,
            "os": "windows",
            "os_version": "11",
            "arch": "amd64",
            "agent_version": "e2e",
            "tags": {"e2e": True},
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
            "description": "E2E policy",
            "schema_version": "1",
            "is_active": True,
            "document": {
                "resources": [
                    {
                        "type": "winget.package",
                        "id": "putty.putty",
                        "package_id": "PuTTY.PuTTY",
                        "ensure": "present",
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
    device_key: str,
) -> None:
    resp = tenant_admin.post(
        "/api/v1/admin/assign-policy-target",
        json={
            "tenant_id": tenant_id,
            "policy_name": POLICY_NAME,
            "device_key": device_key,
            "priority": 50,
            "mode": "enforce",
            "active": True,
        },
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(resp, {200})


def admin_debug(tenant_admin: ApiClient, tenant_id: str, device_id: str) -> dict[str, Any]:
    debug_resp = tenant_admin.get(
        f"/api/v1/admin/devices/{device_id}/debug",
        headers={"X-Tenant-ID": tenant_id},
    )
    assert_status(debug_resp, {200})
    effective_policy = debug_resp.data.get("effective_policy") or {}
    return {
        "summary": debug_resp.data.get("device") or {},
        "sources": effective_policy.get("sources") or [],
        "policy_id": effective_policy.get("policy_id"),
        "policy_name": effective_policy.get("policy_name"),
    }


def fetch_device_policy(device_token: str) -> dict[str, Any]:
    device = ApiClient(BASE_URL, headers={"Authorization": f"Bearer {device_token}"})
    resp = device.get("/api/v1/device/policy")
    assert_status(resp, {200, 304})
    data = resp.data if resp.status_code == 200 else {}
    device.close()
    return {"status": resp.status_code, "data": data}


def submit_report(
    device_token: str,
    policy_snapshot: dict[str, Any],
    summary: dict[str, Any],
    *,
    run_kind: str = "apply",
) -> dict[str, Any]:
    device = ApiClient(BASE_URL, headers={"Authorization": f"Bearer {device_token}"})
    resp = device.post(
        "/api/v1/device/reports",
        json={
            "started_at": now_iso(),
            "ended_at": now_iso(),
            "status": "succeeded",
            "agent_version": "e2e",
            "run_kind": run_kind,
            "effective_policy_hash": policy_snapshot.get("effective_policy_hash"),
            "policy_snapshot": policy_snapshot,
            "summary": summary,
            "items": [],
            "logs": [],
        },
    )
    assert_status(resp, {200})
    device.close()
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


def print_section(title: str, payload: Any) -> None:
    print(f"\n== {title} ==")
    print(json.dumps(payload, indent=2, default=str))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply-backfill",
        action="store_true",
        help="Apply scripts/fix_backfill_tenants.sql before running the scenario.",
    )
    parser.add_argument(
        "--simulate-baseline",
        action="store_true",
        help="Submit a simulated pre-fix run with policy_id/policy_name cleared.",
    )
    args = parser.parse_args()

    print("== E2E: resolve agent no_policy_assigned ==")
    wait_for_server()

    if args.apply_backfill:
        apply_backfill_sql()
        print("Applied backfill SQL.")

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

    upsert_policy(tenant_admin, tenant_id)
    assign_policy_to_device(tenant_admin, tenant_id, DEVICE_KEY)

    admin_debug_info = admin_debug(tenant_admin, tenant_id, device_id)
    device_policy = fetch_device_policy(device_token)
    policy_data = device_policy.get("data") or {}

    baseline_bug = bool(admin_debug_info.get("sources")) and not policy_data.get("policy_id")

    print_section(
        "Admin debug summary",
        {
            "device": admin_debug_info.get("summary"),
            "sources": admin_debug_info.get("sources"),
            "effective_policy_policy_id": admin_debug_info.get("policy_id"),
            "effective_policy_policy_name": admin_debug_info.get("policy_name"),
        },
    )
    print_section(
        "Device policy envelope",
        {
            "status": device_policy.get("status"),
            "policy_id": policy_data.get("policy_id"),
            "policy_name": policy_data.get("policy_name"),
            "schema_version": policy_data.get("schema_version"),
            "sources": policy_data.get("sources"),
        },
    )

    if baseline_bug:
        print("Baseline check: FAIL (policy_id missing in device policy envelope).")
    else:
        print("Baseline check: OK (policy_id present).")

    if args.simulate_baseline:
        simulated_snapshot = {
            "policy_id": None,
            "policy_name": None,
            "schema_version": policy_data.get("schema_version"),
            "effective_policy_hash": policy_data.get("effective_policy_hash"),
        }
        simulated_summary = {
            "reason": "no_policy_assigned",
            "no_policy_assigned": True,
        }
        report = submit_report(device_token, simulated_snapshot, simulated_summary)
        last_run = fetch_last_run(tenant_admin, tenant_id, device_id)
        print_section("Simulated pre-fix run", {"report": report, "last_run": last_run})

    fixed_snapshot = {
        "policy_id": policy_data.get("policy_id"),
        "policy_name": policy_data.get("policy_name"),
        "schema_version": policy_data.get("schema_version"),
        "effective_policy_hash": policy_data.get("effective_policy_hash"),
    }
    fixed_summary = {
        "reason": "policy_applied" if policy_data.get("policy_id") else "no_policy_assigned",
        "no_policy_assigned": not bool(policy_data.get("policy_id")),
    }

    report = submit_report(device_token, fixed_snapshot, fixed_summary)
    last_run = fetch_last_run(tenant_admin, tenant_id, device_id)
    print_section("Fixed run", {"report": report, "last_run": last_run})

    db_info = db_snapshot(device_id, device_token)
    print_section("DB snapshot", db_info)

    if not admin_debug_info.get("sources"):
        die("No effective policy sources found in admin debug.")
    if not policy_data.get("policy_id") or not policy_data.get("policy_name"):
        die("Device policy envelope missing policy_id/policy_name.")
    if last_run.get("summary", {}).get("reason") == "no_policy_assigned":
        die("Latest run still reports no_policy_assigned.")

    print("Success: device policy envelope and run summary reflect assigned policy.")


if __name__ == "__main__":
    main()
