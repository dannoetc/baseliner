from __future__ import annotations

from baseliner_server.db.models import Policy


def _mk_policy(
    name: str,
    *,
    active: bool,
    description: str | None = None,
    document: dict | None = None,
) -> Policy:
    return Policy(
        name=name,
        description=description,
        schema_version="1.0",
        document=document or {"schema_version": "1", "resources": []},
        is_active=bool(active),
    )


def test_admin_policies_list_default_excludes_inactive(client, db):
    p1 = _mk_policy("alpha", active=True, description="aaa")
    p2 = _mk_policy("beta", active=False, description="bbb")
    db.add_all([p1, p2])
    db.commit()

    resp = client.get("/api/v1/admin/policies?limit=200&offset=0")
    assert resp.status_code == 200
    body = resp.json()
    names = [p["name"] for p in body["items"]]
    assert "alpha" in names
    assert "beta" not in names


def test_admin_policies_list_include_inactive(client, db):
    p1 = _mk_policy("alpha", active=True)
    p2 = _mk_policy("beta", active=False)
    db.add_all([p1, p2])
    db.commit()

    resp = client.get("/api/v1/admin/policies?include_inactive=true&limit=200&offset=0")
    assert resp.status_code == 200
    body = resp.json()
    names = [p["name"] for p in body["items"]]
    assert "alpha" in names
    assert "beta" in names


def test_admin_policies_list_q_filters(client, db):
    p1 = _mk_policy("chrome-policy", active=True, description="browser")
    p2 = _mk_policy("firefox-policy", active=True, description="browser")
    p3 = _mk_policy("windows-core", active=True, description="os baseline")
    db.add_all([p1, p2, p3])
    db.commit()

    resp = client.get("/api/v1/admin/policies?q=fire&limit=200&offset=0")
    assert resp.status_code == 200
    body = resp.json()
    names = [p["name"] for p in body["items"]]
    assert "firefox-policy" in names
    assert "chrome-policy" not in names
    assert "windows-core" not in names


def test_admin_policies_show(client, db):
    p = _mk_policy("alpha", active=True, description="hello")
    db.add(p)
    db.commit()

    resp = client.get(f"/api/v1/admin/policies/{p.id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == str(p.id)
    assert body["name"] == "alpha"
    assert body["description"] == "hello"
    assert body["is_baseline_pack"] is False
    assert body["baseline_frameworks"] == []
    assert isinstance(body["document"], dict)


def test_admin_policies_list_baseline_pack_only_filter(client, db):
    p1 = _mk_policy(
        "cis-pack",
        active=True,
        document={
            "schema_version": "1",
            "resources": [],
            "baseline_pack": {"frameworks": ["CIS", "NIST", " "]},
        },
    )
    p2 = _mk_policy("regular-policy", active=True)
    db.add_all([p1, p2])
    db.commit()

    resp = client.get("/api/v1/admin/policies?baseline_pack_only=true&limit=200&offset=0")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["name"] == "cis-pack"
    assert item["is_baseline_pack"] is True
    assert item["baseline_frameworks"] == ["CIS", "NIST"]


def test_admin_policies_list_baseline_pack_detects_resource_controls_without_metadata(client, db):
    inferred = _mk_policy(
        "legacy-compliance-pack",
        active=True,
        document={
            "schema_version": "1",
            "resources": [
                {
                    "type": "winget.package",
                    "id": "notepad++.notepad++",
                    "package_id": "Notepad++.Notepad++",
                    "ensure": "present",
                    "controls": [
                        {
                            "framework": "CIS-Controls-v8",
                            "control_id": "2.7",
                            "title": "Allowlist Authorized Software",
                            "severity": "high",
                        },
                        {
                            "framework": "NIST-800-53",
                            "control_id": "CM-6",
                            "title": "Configuration Settings",
                            "severity": "medium",
                        },
                    ],
                }
            ],
        },
    )
    regular = _mk_policy("regular-policy", active=True)
    db.add_all([inferred, regular])
    db.commit()

    resp = client.get("/api/v1/admin/policies?baseline_pack_only=true&limit=200&offset=0")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["name"] == "legacy-compliance-pack"
    assert item["is_baseline_pack"] is True
    assert item["baseline_frameworks"] == ["CIS-Controls-v8", "NIST-800-53"]
