from __future__ import annotations

from fastapi.testclient import TestClient


def test_clone_and_version_flow(client: TestClient) -> None:
    r_global = client.post(
        "/api/v1/admin/script-library",
        json={
            "name": "GlobalSeed",
            "language": "powershell",
            "body": "Write-Host 'g'",
            "scope": "global",
        },
    )
    assert r_global.status_code == 200, r_global.text
    gid = r_global.json()["item"]["id"]

    r_clone = client.post(
        f"/api/v1/admin/script-library/{gid}/clone", json={"new_name": "Local Clone"}
    )
    assert r_clone.status_code == 200, r_clone.text
    local_item = r_clone.json()["item"]
    assert local_item["origin_item_id"] == gid

    rid = local_item["id"]
    r_draft = client.post(
        f"/api/v1/admin/script-library/{rid}/versions",
        json={"content": "Write-Host 'draft'", "message": "edit"},
    )
    assert r_draft.status_code == 200, r_draft.text
    draft_vid = r_draft.json()["version"]["id"]

    r_pub = client.post(f"/api/v1/admin/script-library/versions/{draft_vid}/publish")
    assert r_pub.status_code == 200, r_pub.text
    assert r_pub.json()["item"]["latest_published_version_id"] == draft_vid
