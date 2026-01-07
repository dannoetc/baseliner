from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient


def test_script_library_crud_and_policy_refs(client: TestClient) -> None:
    body = "Write-Host 'pre'"
    r = client.post(
        "/api/v1/script-library",
        json={"name": "PreScript", "language": "powershell", "body": body, "scope": "global"},
    )
    assert r.status_code == 200, r.text
    item = r.json()["item"]
    item_id = item["id"]
    sha = item["sha256"]
    assert sha == hashlib.sha256(body.encode("utf-8")).hexdigest()

    r_list = client.get("/api/v1/script-library")
    assert r_list.status_code == 200, r_list.text
    assert any(it["id"] == item_id for it in r_list.json()["items"])

    r_detail = client.get(f"/api/v1/script-library/{item_id}")
    assert r_detail.status_code == 200, r_detail.text

    bad_policy = {
        "name": "bad-ref",
        "description": "should fail",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "winget.package",
                    "package_id": "Contoso.App",
                    "pre_install_ref": {
                        "id": item_id,
                        "kind": "pre_install",
                        "sha256": "0" * 64,
                    },
                }
            ]
        },
    }
    r_bad = client.post("/api/v1/admin/policies", json=bad_policy)
    assert r_bad.status_code == 422, r_bad.text

    good_policy = bad_policy | {
        "name": "good-ref",
        "document": {
            "resources": [
                {
                    "type": "winget.package",
                    "package_id": "Contoso.App",
                    "pre_install_ref": {"id": item_id, "kind": "pre_install", "sha256": sha},
                }
            ]
        },
    }
    r_good = client.post("/api/v1/admin/policies", json=good_policy)
    assert r_good.status_code == 200, r_good.text

    r_del = client.delete(f"/api/v1/script-library/{item_id}")
    assert r_del.status_code == 204, r_del.text
    r_missing = client.get(f"/api/v1/script-library/{item_id}")
    assert r_missing.status_code == 404
