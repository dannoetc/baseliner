#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import secrets
import sys
import uuid
from pathlib import Path
from typing import Any

import requests  # type: ignore[import-untyped]

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVER_SRC = REPO_ROOT / "server" / "src"
if str(SERVER_SRC) not in sys.path:
    sys.path.insert(0, str(SERVER_SRC))

from baseliner_server.api.deps import hash_admin_key, hash_token  # noqa: E402
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, ensure_default_tenant  # noqa: E402
from baseliner_server.db.models import (  # noqa: E402
    AdminKey,
    AdminScope,
    Device,
    DeviceAuthToken,
    DeviceStatus,
    Policy,
    PolicyAssignment,
    Tenant,
)
from baseliner_server.db.session import SessionLocal  # noqa: E402

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
SUPERADMIN_KEY = os.getenv("BASELINER_ADMIN_KEY", "test-admin-key")
TENANT_NAME = os.getenv("E2E_TENANT_NAME", "E2E Tenant")
POLICY_NAME = os.getenv("E2E_POLICY_NAME", "E2E Policy")
DEVICE_KEY = os.getenv("E2E_DEVICE_KEY", "DUMMY-KEY")


class ApiError(RuntimeError):
    pass


def _redact_headers(headers: dict[str, str] | None) -> dict[str, str] | None:
    if not headers:
        return headers
    redacted = dict(headers)
    if "X-Admin-Key" in redacted and redacted["X-Admin-Key"]:
        key = redacted["X-Admin-Key"]
        redacted["X-Admin-Key"] = f"{key[:6]}..." if len(key) > 6 else "***"
    return redacted


def _print_request(method: str, url: str, headers: dict[str, str] | None, payload: Any) -> None:
    print("\n=== REQUEST ===")
    print(f"{method} {url}")
    if headers:
        print("Headers:")
        print(json.dumps(_redact_headers(headers), indent=2, default=str))
    if payload is not None:
        print("Payload:")
        print(json.dumps(payload, indent=2, default=str))


def _print_response(resp: requests.Response) -> None:
    print("=== RESPONSE ===")
    print(f"Status: {resp.status_code}")
    body = None
    try:
        body = resp.json()
    except Exception:
        body = resp.text
    print("Body:")
    print(json.dumps(body, indent=2, default=str) if isinstance(body, (dict, list)) else body)


def api_request(
    session: requests.Session,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    payload: Any | None = None,
    params: dict[str, Any] | None = None,
) -> requests.Response:
    url = f"{BASE_URL}{path}"
    _print_request(method, url, headers, payload)
    resp = session.request(method, url, headers=headers, json=payload, params=params, timeout=30)
    _print_response(resp)
    return resp


def require_ok(resp: requests.Response, label: str) -> dict[str, Any]:
    if resp.status_code >= 200 and resp.status_code < 300:
        if resp.content:
            try:
                return resp.json()
            except Exception:
                return {}
        return {}
    raise ApiError(f"{label} failed with status {resp.status_code}")


def get_openapi(session: requests.Session) -> dict[str, Any]:
    resp = api_request(session, "GET", "/openapi.json")
    if resp.status_code != 200:
        raise ApiError("Failed to load /openapi.json")
    return resp.json()


def _db_session():
    return SessionLocal()


def _db_get_or_create_tenant(name: str) -> Tenant:
    db = _db_session()
    try:
        ensure_default_tenant(db)
        existing = db.query(Tenant).filter(Tenant.name == name).one_or_none()
        if existing:
            return existing
        tenant = Tenant(name=name, is_active=True)
        db.add(tenant)
        db.commit()
        db.refresh(tenant)
        return tenant
    finally:
        db.close()


def _to_uuid(value: str) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _db_issue_admin_key(tenant_id: str) -> str:
    db = _db_session()
    try:
        raw = secrets.token_urlsafe(32)
        key_row = AdminKey(
            tenant_id=_to_uuid(tenant_id),
            key_hash=hash_admin_key(raw),
            scope=AdminScope.tenant_admin,
        )
        db.add(key_row)
        db.commit()
        return raw
    finally:
        db.close()


def _db_get_or_create_device(tenant_id: str, device_key: str) -> Device:
    db = _db_session()
    try:
        ensure_default_tenant(db)
        device = (
            db.query(Device)
            .filter(Device.device_key == device_key, Device.tenant_id == _to_uuid(tenant_id))
            .one_or_none()
        )
        if device:
            if device.status != DeviceStatus.active:
                device.status = DeviceStatus.active
                db.add(device)
                db.commit()
            return device
        raw_token = secrets.token_urlsafe(32)
        token_hash = hash_token(raw_token)
        device = Device(
            tenant_id=_to_uuid(tenant_id),
            device_key=device_key,
            hostname="e2e-device",
            os="windows",
            os_version="11",
            arch="x64",
            agent_version="e2e",
            auth_token_hash=token_hash,
            status=DeviceStatus.active,
        )
        db.add(device)
        db.flush()
        db.add(
            DeviceAuthToken(
                tenant_id=_to_uuid(tenant_id),
                device_id=device.id,
                token_hash=token_hash,
            )
        )
        db.commit()
        db.refresh(device)
        return device
    finally:
        db.close()


def _db_upsert_policy(tenant_id: str, policy_name: str) -> Policy:
    db = _db_session()
    try:
        existing = (
            db.query(Policy)
            .filter(Policy.tenant_id == _to_uuid(tenant_id), Policy.name == policy_name)
            .one_or_none()
        )
        if existing:
            return existing
        policy = Policy(
            tenant_id=_to_uuid(tenant_id),
            name=policy_name,
            description="E2E policy",
            schema_version="1.0",
            document={"resources": []},
            is_active=True,
        )
        db.add(policy)
        db.commit()
        db.refresh(policy)
        return policy
    finally:
        db.close()


def _db_has_assignment(tenant_id: str, policy_id: str, device_id: str) -> bool:
    db = _db_session()
    try:
        row = (
            db.query(PolicyAssignment)
            .filter(
                PolicyAssignment.tenant_id == _to_uuid(tenant_id),
                PolicyAssignment.policy_id == _to_uuid(policy_id),
                PolicyAssignment.device_id == _to_uuid(device_id),
            )
            .one_or_none()
        )
        return row is not None
    finally:
        db.close()


def main() -> int:
    session = requests.Session()
    openapi = get_openapi(session)
    paths = set(openapi.get("paths", {}).keys())

    required_paths = [
        "/api/v1/admin/assign-policy-target",
        "/api/v1/admin/policies",
        "/api/v1/admin/devices",
    ]
    for p in required_paths:
        if p not in paths:
            raise ApiError(f"Missing required path in openapi: {p}")

    superadmin_headers = {
        "X-Admin-Key": SUPERADMIN_KEY,
        "X-Tenant-ID": str(DEFAULT_TENANT_ID),
    }

    tenant_id = None
    if "/api/v1/admin/tenants" in paths:
        resp = api_request(session, "GET", "/api/v1/admin/tenants", headers=superadmin_headers)
        data = require_ok(resp, "List tenants")
        for item in data.get("items", []):
            if item.get("name") == TENANT_NAME:
                tenant_id = item.get("id")
                break
        if not tenant_id:
            resp = api_request(
                session,
                "POST",
                "/api/v1/admin/tenants",
                headers=superadmin_headers,
                payload={"name": TENANT_NAME, "is_active": True},
            )
            data = require_ok(resp, "Create tenant")
            tenant_id = data["tenant"]["id"]
    else:
        tenant = _db_get_or_create_tenant(TENANT_NAME)
        tenant_id = str(tenant.id)

    if not tenant_id:
        raise ApiError("Unable to resolve tenant_id")

    admin_key = None
    if "/api/v1/admin/tenants/{tenant_id}/admin-keys" in paths:
        resp = api_request(
            session,
            "POST",
            f"/api/v1/admin/tenants/{tenant_id}/admin-keys",
            headers=superadmin_headers,
            payload={"scope": "tenant_admin", "note": "e2e"},
        )
        data = require_ok(resp, "Issue admin key")
        admin_key = data.get("admin_key") or data.get("token")
    else:
        admin_key = _db_issue_admin_key(tenant_id)

    if not admin_key:
        raise ApiError("Unable to issue admin key")

    admin_headers = {"X-Admin-Key": admin_key, "X-Tenant-ID": tenant_id}

    if "/api/v1/admin/whoami" in paths:
        resp = api_request(session, "GET", "/api/v1/admin/whoami", headers=admin_headers)
        require_ok(resp, "Whoami")

    device_id = None
    if "/api/v1/admin/devices" in paths:
        resp = api_request(
            session,
            "GET",
            "/api/v1/admin/devices",
            headers=admin_headers,
            params={"limit": 100},
        )
        data = require_ok(resp, "List devices")
        for item in data.get("items", []):
            if item.get("device_key") == DEVICE_KEY:
                device_id = item.get("id")
                status = (item.get("status") or "active").lower()
                if status != "active" and "/api/v1/admin/devices/{device_id}/reactivate" in paths:
                    api_request(
                        session,
                        "POST",
                        f"/api/v1/admin/devices/{device_id}/reactivate",
                        headers=admin_headers,
                    )
                break

    if not device_id and "/api/v1/admin/enroll-tokens" in paths and "/api/v1/enroll" in paths:
        resp = api_request(
            session,
            "POST",
            "/api/v1/admin/enroll-tokens",
            headers=admin_headers,
            payload={"ttl_seconds": 3600, "note": "e2e"},
        )
        data = require_ok(resp, "Create enroll token")
        enroll_token = data.get("enroll_token") or data.get("token")
        if not enroll_token:
            raise ApiError("Enroll token missing")
        resp = api_request(
            session,
            "POST",
            "/api/v1/enroll",
            headers={"X-Tenant-ID": tenant_id},
            payload={
                "enroll_token": enroll_token,
                "device_key": DEVICE_KEY,
                "hostname": "e2e-device",
                "os": "windows",
                "os_version": "11",
                "arch": "x64",
                "agent_version": "e2e",
                "tags": {"source": "e2e"},
            },
        )
        data = require_ok(resp, "Enroll device")
        device_id = data.get("device_id")

    if not device_id:
        device = _db_get_or_create_device(tenant_id, DEVICE_KEY)
        device_id = str(device.id)

    if not device_id:
        raise ApiError("Unable to resolve device_id")

    policy_id = None
    if "/api/v1/admin/policies" in paths:
        resp = api_request(
            session,
            "POST",
            "/api/v1/admin/policies",
            headers=admin_headers,
            payload={
                "name": POLICY_NAME,
                "description": "E2E policy",
                "schema_version": "1.0",
                "document": {"resources": []},
                "is_active": True,
            },
        )
        data = require_ok(resp, "Upsert policy")
        policy_id = data.get("policy_id")

        resp = api_request(
            session,
            "GET",
            "/api/v1/admin/policies",
            headers=admin_headers,
            params={"limit": 100},
        )
        require_ok(resp, "List policies")
    else:
        policy = _db_upsert_policy(tenant_id, POLICY_NAME)
        policy_id = str(policy.id)

    if not policy_id:
        raise ApiError("Unable to resolve policy_id")

    assign_payload = {
        "tenant_id": tenant_id,
        "policy_name": POLICY_NAME,
        "device_key": DEVICE_KEY,
        "priority": 50,
        "active": True,
        "mode": "enforce",
    }

    assign_resp = api_request(
        session,
        "POST",
        "/api/v1/admin/assign-policy-target",
        headers=admin_headers,
        payload=assign_payload,
    )

    if assign_resp.status_code != 200:
        detail = None
        try:
            detail = assign_resp.json()
        except Exception:
            detail = assign_resp.text
        if assign_resp.status_code == 404 or (
            isinstance(detail, dict) and "Policy not found" in json.dumps(detail)
        ):
            print("\n--- Debug: policy/device lookup context ---")
            print("Sending policy_name (not policy_id):", POLICY_NAME)
            if "/api/v1/admin/whoami" in paths:
                api_request(session, "GET", "/api/v1/admin/whoami", headers=admin_headers)
            if "/api/v1/admin/policies" in paths:
                api_request(
                    session,
                    "GET",
                    "/api/v1/admin/policies",
                    headers=admin_headers,
                    params={"limit": 100},
                )
            if "/api/v1/admin/devices" in paths:
                api_request(
                    session,
                    "GET",
                    "/api/v1/admin/devices",
                    headers=admin_headers,
                    params={"limit": 100},
                )
        raise ApiError("Assign policy target failed")

    assignment_found = False
    if "/api/v1/admin/devices/{device_id}/assignments" in paths:
        resp = api_request(
            session,
            "GET",
            f"/api/v1/admin/devices/{device_id}/assignments",
            headers=admin_headers,
        )
        data = require_ok(resp, "List device assignments")
        for item in data.get("assignments", []):
            if item.get("policy_name") == POLICY_NAME:
                assignment_found = True
                break
    else:
        assignment_found = _db_has_assignment(tenant_id, policy_id, device_id)

    if not assignment_found:
        raise ApiError("Assignment not found after assign-policy-target")

    print("\nE2E assign-policy-target flow succeeded.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as exc:
        print(f"ERROR: {exc}")
        sys.exit(1)
