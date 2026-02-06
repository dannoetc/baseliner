from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from baseliner_server.api.deps import hash_admin_key
from baseliner_server.db.models import (
    AdminKey,
    AdminScope,
    SoftwareLibraryItem,
    SoftwareLibraryScope,
    SoftwareSourceType,
    Tenant,
)
from fastapi.testclient import TestClient


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _create_tenant_with_admin(db, *, name: str, admin_key: str) -> Tenant:
    tenant = Tenant(id=uuid.uuid4(), name=name, created_at=_utcnow(), is_active=True)
    db.add(tenant)
    db.add(
        AdminKey(
            tenant_id=tenant.id,
            key_hash=hash_admin_key(admin_key),
            scope=AdminScope.tenant_admin,
            note=name,
        )
    )
    db.commit()
    return tenant


def _make_enroll_payload(token: str, *, device_key: str) -> dict:
    return {
        "enroll_token": token,
        "device_key": device_key,
        "hostname": f"host-{device_key}",
        "os": "windows",
        "arch": "x64",
        "agent_version": "1.0.0",
        "tags": {},
    }


def _device_headers(token: str) -> dict[str, str]:
    # Ensure admin headers don't get accidentally applied.
    return {"Authorization": f"Bearer {token}", "X-Admin-Key": "", "X-Tenant-ID": ""}


def test_policy_can_reference_global_software_library_item_end_to_end(
    client: TestClient, db
) -> None:
    # Create a global catalog item (superadmin default headers on client)
    r = client.post(
        "/api/v1/admin/software-library/items",
        json={
            "name": "Google Chrome",
            "publisher": "Google",
            "category": "browser",
            "source_type": "winget",
            "winget_id": "Google.Chrome",
        },
    )
    assert r.status_code == 200, r.text
    global_item_id = r.json()["item"]["id"]

    # Create a tenant + tenant admin key directly in DB (keeps test fast)
    tenant = _create_tenant_with_admin(db, name="t_pol_swlib", admin_key="t-pol-swlib-key")
    headers = {"X-Admin-Key": "t-pol-swlib-key", "X-Tenant-ID": str(tenant.id)}

    # Create a policy referencing the software library item
    policy = {
        "name": "uses-chrome",
        "description": "uses global swlib item",
        "schema_version": "1.0",
        "document": {
            "resources": [
                {
                    "type": "software.library_item",
                    "id": global_item_id,
                    "ensure": "present",
                }
            ]
        },
        "is_active": True,
    }
    r = client.post("/api/v1/admin/policies", headers=headers, json=policy)
    assert r.status_code == 200, r.text

    # Enroll a device into the tenant
    tok = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    assert tok.status_code == 200, tok.text
    enroll = client.post(
        "/api/v1/enroll",
        headers=headers,
        json=_make_enroll_payload(tok.json()["token"], device_key="SWLIB-DEV1"),
    )
    assert enroll.status_code == 200, enroll.text
    device = enroll.json()

    # Assign policy and fetch effective device policy
    assign = client.post(
        "/api/v1/admin/assign-policy",
        headers=headers,
        json={
            "device_id": device["device_id"],
            "policy_name": "uses-chrome",
            "priority": 10,
            "mode": "enforce",
        },
    )
    assert assign.status_code == 200, assign.text

    eff = client.get("/api/v1/device/policy", headers=_device_headers(device["device_token"]))
    assert eff.status_code == 200, eff.text
    body = eff.json()

    resources = body["effective_policy"]["document"]["resources"]
    assert any(r.get("type") == "winget.package" for r in resources)
    assert all(r.get("type") != "software.library_item" for r in resources)
    winget = next(r for r in resources if r.get("type") == "winget.package")
    assert winget.get("software_item_id") == global_item_id
    assert winget.get("software_version_id")
    assert winget.get("definition_sha256")


def test_policy_upsert_rejects_invalid_swlib_reference(client: TestClient, db) -> None:
    tenant = _create_tenant_with_admin(db, name="t_pol_swlib_bad", admin_key="t-pol-swlib-bad")
    headers = {"X-Admin-Key": "t-pol-swlib-bad", "X-Tenant-ID": str(tenant.id)}

    policy = {
        "name": "bad-ref",
        "description": "bad swlib",
        "schema_version": "1.0",
        "document": {
            "resources": [
                {
                    "type": "software.library_item",
                    "id": str(uuid.uuid4()),
                    "ensure": "present",
                }
            ]
        },
        "is_active": True,
    }

    r = client.post("/api/v1/admin/policies", headers=headers, json=policy)
    assert r.status_code == 422, r.text
    detail = r.json().get("detail")
    assert isinstance(detail, dict)
    assert detail.get("errors")


def test_powershell_swlib_scripts_are_fetched_via_device_endpoint(client: TestClient, db) -> None:
    tenant = _create_tenant_with_admin(db, name="t_pol_swlib_ps", admin_key="t-pol-swlib-ps")
    headers = {"X-Admin-Key": "t-pol-swlib-ps", "X-Tenant-ID": str(tenant.id)}

    item_id = uuid.uuid4()
    db.add(
        SoftwareLibraryItem(
            id=item_id,
            scope=SoftwareLibraryScope.local,
            tenant_id=tenant.id,
            name="LOB App",
            publisher="Acme",
            category="lob",
            source_type=SoftwareSourceType.powershell,
            ps_script="Write-Output 'install'; exit 0",
            detect_script="exit 1",
            install_timeout_seconds=60,
            active=True,
        )
    )
    db.commit()

    policy = {
        "name": "uses-lob",
        "description": "uses tenant powershell swlib item",
        "schema_version": "1.0",
        "document": {
            "resources": [
                {
                    "type": "software.library_item",
                    "id": str(item_id),
                    "ensure": "present",
                }
            ]
        },
        "is_active": True,
    }
    r = client.post("/api/v1/admin/policies", headers=headers, json=policy)
    assert r.status_code == 200, r.text

    tok = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    assert tok.status_code == 200, tok.text
    enroll = client.post(
        "/api/v1/enroll",
        headers=headers,
        json=_make_enroll_payload(tok.json()["token"], device_key="SWLIB-PS1"),
    )
    assert enroll.status_code == 200, enroll.text
    device = enroll.json()

    assign = client.post(
        "/api/v1/admin/assign-policy",
        headers=headers,
        json={
            "device_id": device["device_id"],
            "policy_name": "uses-lob",
            "priority": 10,
            "mode": "enforce",
        },
    )
    assert assign.status_code == 200, assign.text

    eff = client.get("/api/v1/device/policy", headers=_device_headers(device["device_token"]))
    assert eff.status_code == 200, eff.text
    body = eff.json()
    resources = body["effective_policy"]["document"]["resources"]
    ps = [r for r in resources if r.get("type") == "script.powershell"]
    assert ps, resources
    ps_res = ps[0]
    assert isinstance(ps_res.get("detect_ref"), dict)
    assert isinstance(ps_res.get("remediate_ref"), dict)
    assert "detect" not in ps_res
    assert "script" not in ps_res
    assert "remediate" not in ps_res

    # Device fetch endpoint returns script bodies and marks responses no-store.
    det = client.get(
        f"/api/v1/device/software-library/items/{item_id}/script?kind=detect",
        headers=_device_headers(device["device_token"]),
    )
    assert det.status_code == 200, det.text
    assert det.headers.get("Cache-Control") == "no-store"
    det_body = det.json()
    assert "exit 1" in det_body.get("script", "")
    det_sha = hashlib.sha256(det_body["script"].encode("utf-8")).hexdigest()
    assert det_body["sha256"] == det_sha
    assert det.headers.get("ETag") is not None

    inst = client.get(
        f"/api/v1/device/software-library/items/{item_id}/script?kind=install",
        headers=_device_headers(device["device_token"]),
    )
    assert inst.status_code == 200, inst.text
    assert inst.headers.get("Cache-Control") == "no-store"
    inst_body = inst.json()
    assert "install" in inst_body.get("script", "")
    inst_sha = hashlib.sha256(inst_body["script"].encode("utf-8")).hexdigest()
    assert inst_body["sha256"] == inst_sha
    etag = inst.headers.get("ETag")
    assert etag is not None

    # If-None-Match short-circuit (agent caching)
    not_modified = client.get(
        f"/api/v1/device/software-library/items/{item_id}/script?kind=install",
        headers={**_device_headers(device["device_token"]), "If-None-Match": etag},
    )
    assert not_modified.status_code == 304


def test_swlib_powershell_uses_script_refs_and_device_can_fetch_scripts(
    client: TestClient, db
) -> None:
    tenant = _create_tenant_with_admin(db, name="t_pol_swlib_ps", admin_key="t-pol-swlib-ps")
    headers = {"X-Admin-Key": "t-pol-swlib-ps", "X-Tenant-ID": str(tenant.id)}

    item_id = uuid.uuid4()
    db.add(
        SoftwareLibraryItem(
            id=item_id,
            scope=SoftwareLibraryScope.local,
            tenant_id=tenant.id,
            name="LOB Tool",
            publisher="Acme",
            category="lob",
            source_type=SoftwareSourceType.powershell,
            ps_script="Write-Output 'install'; exit 0",
            detect_script="exit 1",
            install_timeout_seconds=60,
            active=True,
        )
    )
    db.commit()

    policy = {
        "name": "uses-lob-tool",
        "description": "uses tenant swlib ps item",
        "schema_version": "1.0",
        "document": {
            "resources": [
                {
                    "type": "software.library_item",
                    "id": str(item_id),
                    "ensure": "present",
                }
            ]
        },
        "is_active": True,
    }
    r = client.post("/api/v1/admin/policies", headers=headers, json=policy)
    assert r.status_code == 200, r.text

    tok = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    assert tok.status_code == 200, tok.text
    enroll = client.post(
        "/api/v1/enroll",
        headers=headers,
        json=_make_enroll_payload(tok.json()["token"], device_key="SWLIB-PS-1"),
    )
    assert enroll.status_code == 200, enroll.text
    device = enroll.json()

    assign = client.post(
        "/api/v1/admin/assign-policy",
        headers=headers,
        json={
            "device_id": device["device_id"],
            "policy_name": "uses-lob-tool",
            "priority": 10,
            "mode": "enforce",
        },
    )
    assert assign.status_code == 200, assign.text

    eff = client.get("/api/v1/device/policy", headers=_device_headers(device["device_token"]))
    assert eff.status_code == 200, eff.text
    resources = eff.json()["effective_policy"]["document"]["resources"]

    ps = next((r for r in resources if r.get("type") == "script.powershell"), None)
    assert ps is not None
    assert ps.get("id") == str(item_id)
    assert isinstance(ps.get("detect_ref"), dict)
    assert isinstance(ps.get("remediate_ref"), dict)
    assert "detect" not in ps
    assert "script" not in ps
    assert "remediate" not in ps

    # Device can fetch scripts via device-auth endpoint.
    det = client.get(
        f"/api/v1/device/software-library/items/{item_id}/script?kind=detect",
        headers=_device_headers(device["device_token"]),
    )
    assert det.status_code == 200, det.text
    assert det.headers.get("cache-control") == "no-store"
    assert det.json().get("script") == "exit 1"

    inst = client.get(
        f"/api/v1/device/software-library/items/{item_id}/script?kind=install",
        headers=_device_headers(device["device_token"]),
    )
    assert inst.status_code == 200, inst.text
    assert inst.headers.get("cache-control") == "no-store"
    assert "install" in inst.json().get("script", "")


def test_swlib_powershell_absent_requires_uninstall(client: TestClient, db) -> None:
    tenant = _create_tenant_with_admin(
        db, name="t_pol_swlib_ps_abs", admin_key="t-pol-swlib-ps-abs"
    )
    headers = {"X-Admin-Key": "t-pol-swlib-ps-abs", "X-Tenant-ID": str(tenant.id)}

    item_id = uuid.uuid4()
    db.add(
        SoftwareLibraryItem(
            id=item_id,
            scope=SoftwareLibraryScope.local,
            tenant_id=tenant.id,
            name="LOB App",
            publisher="Acme",
            category="lob",
            source_type=SoftwareSourceType.powershell,
            ps_script="Write-Output 'install'; exit 0",
            detect_script="exit 0",
            active=True,
        )
    )
    db.commit()

    policy = {
        "name": "uses-lob-absent",
        "description": "uses tenant powershell swlib item",
        "schema_version": "1.0",
        "document": {
            "resources": [
                {
                    "type": "software.library_item",
                    "id": str(item_id),
                    "ensure": "absent",
                }
            ]
        },
        "is_active": True,
    }

    r = client.post("/api/v1/admin/policies", headers=headers, json=policy)
    assert r.status_code == 422, r.text
    detail = r.json().get("detail")
    assert isinstance(detail, dict)
    messages = [er.get("message", "") for er in detail.get("errors", []) if isinstance(er, dict)]
    assert any("uninstall" in msg for msg in messages)


def test_swlib_powershell_absent_uses_uninstall_and_sets_ensure(client: TestClient, db) -> None:
    tenant = _create_tenant_with_admin(
        db, name="t_pol_swlib_ps_abs_ok", admin_key="t-pol-swlib-ps-abs-ok"
    )
    headers = {"X-Admin-Key": "t-pol-swlib-ps-abs-ok", "X-Tenant-ID": str(tenant.id)}

    item_id = uuid.uuid4()
    db.add(
        SoftwareLibraryItem(
            id=item_id,
            scope=SoftwareLibraryScope.local,
            tenant_id=tenant.id,
            name="LOB App",
            publisher="Acme",
            category="lob",
            source_type=SoftwareSourceType.powershell,
            ps_script="Write-Output 'install'; exit 0",
            ps_uninstall_script="Write-Output 'uninstall'; exit 0",
            detect_script="exit 0",
            install_timeout_seconds=30,
            active=True,
        )
    )
    db.commit()

    policy = {
        "name": "removes-lob",
        "description": "removes tenant powershell swlib item",
        "schema_version": "1.0",
        "document": {
            "resources": [
                {
                    "type": "software.library_item",
                    "id": str(item_id),
                    "ensure": "absent",
                }
            ]
        },
        "is_active": True,
    }

    r = client.post("/api/v1/admin/policies", headers=headers, json=policy)
    assert r.status_code == 200, r.text

    tok = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    assert tok.status_code == 200, tok.text
    enroll = client.post(
        "/api/v1/enroll",
        headers=headers,
        json=_make_enroll_payload(tok.json()["token"], device_key="SWLIB-PS-ABS-1"),
    )
    assert enroll.status_code == 200, enroll.text
    device = enroll.json()

    assign = client.post(
        "/api/v1/admin/assign-policy",
        headers=headers,
        json={
            "device_id": device["device_id"],
            "policy_name": "removes-lob",
            "priority": 10,
            "mode": "enforce",
        },
    )
    assert assign.status_code == 200, assign.text

    eff = client.get("/api/v1/device/policy", headers=_device_headers(device["device_token"]))
    assert eff.status_code == 200, eff.text
    resources = eff.json()["effective_policy"]["document"]["resources"]

    ps = next((r for r in resources if r.get("type") == "script.powershell"), None)
    assert ps is not None
    assert ps.get("ensure") == "absent"
    assert isinstance(ps.get("remediate_ref"), dict)
    assert ps.get("remediate_ref", {}).get("kind") == "uninstall"


def test_winget_software_library_includes_script_refs(client: TestClient, db) -> None:
    script_body = "Write-Host 'pre'"
    script_resp = client.post(
        "/api/v1/script-library",
        json={"name": "Pre", "body": script_body, "language": "powershell", "scope": "global"},
    )
    assert script_resp.status_code == 200, script_resp.text
    script_item = script_resp.json()["item"]
    script_id = script_item["id"]
    script_sha = script_item["sha256"]

    tenant = _create_tenant_with_admin(db, name="t_swlib_script", admin_key="t-swlib-script")
    headers = {"X-Admin-Key": "t-swlib-script", "X-Tenant-ID": str(tenant.id)}

    r = client.post(
        f"/api/v1/admin/tenants/{tenant.id}/software-library/items",
        headers=headers,
        json={
            "name": "ContosoApp",
            "source_type": "winget",
            "winget_id": "Contoso.App",
            "pre_install_script_id": script_id,
            "post_install_script_id": script_id,
        },
    )
    assert r.status_code == 200, r.text
    item_id = r.json()["item"]["id"]

    policy = {
        "name": "uses-ref",
        "description": "swlib with scripts",
        "schema_version": "1.0",
        "document": {"resources": [{"type": "software.library_item", "id": item_id}]},
        "is_active": True,
    }
    r_pol = client.post("/api/v1/admin/policies", headers=headers, json=policy)
    assert r_pol.status_code == 200, r_pol.text

    tok = client.post("/api/v1/admin/enroll-tokens", headers=headers, json={})
    enroll = client.post(
        "/api/v1/enroll",
        headers=headers,
        json=_make_enroll_payload(tok.json()["token"], device_key="SWLIB-SCRIPT1"),
    )
    device = enroll.json()
    assign = client.post(
        "/api/v1/admin/assign-policy",
        headers=headers,
        json={
            "device_id": device["device_id"],
            "policy_name": "uses-ref",
            "priority": 10,
            "mode": "enforce",
        },
    )
    assert assign.status_code == 200, assign.text

    eff = client.get("/api/v1/device/policy", headers=_device_headers(device["device_token"]))
    assert eff.status_code == 200, eff.text
    resources = eff.json()["effective_policy"]["document"]["resources"]
    winget_res = next(r for r in resources if r.get("type") == "winget.package")
    assert winget_res["pre_install_ref"]["id"] == script_id
    assert winget_res["post_install_ref"]["sha256"] == script_sha
