import io
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from baseliner_server.core.config import settings
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID
from baseliner_server.db.models import EnrollToken
from fastapi.testclient import TestClient
from sqlalchemy import select


def _seed_payload_dir(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "_internal").mkdir(parents=True, exist_ok=True)
    (root / "baseliner-agent.exe").write_bytes(b"MZ-test-agent")
    (root / "_internal" / "runtime.dll").write_bytes(b"runtime")
    (root / "README.md").write_text("ignored", encoding="utf-8")


def test_agent_installer_requires_admin(user_client: TestClient):
    resp = user_client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/agent-installer",
        json={},
        headers={"X-Admin-Key": "not-valid"},
    )
    assert resp.status_code in {401, 403}


def test_agent_installer_creates_zip_and_token(client: TestClient, db, tmp_path, monkeypatch):
    payload_dir = tmp_path / "agent-payload"
    _seed_payload_dir(payload_dir)
    monkeypatch.setattr(settings, "agent_installer_payload_dir", str(payload_dir))
    monkeypatch.setattr(settings, "agent_installer_payload_max_bytes", 10_000_000)

    resp = client.post(f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/agent-installer", json={})
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("content-type", "").startswith("application/zip")
    cd = resp.headers.get("content-disposition", "")
    assert "attachment" in cd

    bundle = io.BytesIO(resp.content)
    with zipfile.ZipFile(bundle) as zf:
        names = set(zf.namelist())
        assert {"agent.toml", "agent/Install-BaselinerAgent.ps1", "install-tenant.ps1"}.issubset(
            names
        )
        assert "agent/baseliner-agent.exe" in names
        assert "agent/_internal/runtime.dll" in names
        agent_cfg = zf.read("agent.toml").decode("utf-8")
        assert "server_url" in agent_cfg
        assert f'tenant_id = "{DEFAULT_TENANT_ID}"' in agent_cfg
        assert "enroll_token" in agent_cfg
        assert "bulk_token_id" not in agent_cfg

    db.expire_all()
    tok = db.scalar(select(EnrollToken).order_by(EnrollToken.created_at.desc()))
    assert tok is not None
    assert tok.tenant_id == DEFAULT_TENANT_ID
    assert tok.used_at is None
    assert tok.expires_at is not None
    expires_at = tok.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    assert expires_at > datetime.now(timezone.utc)


def test_agent_installer_bulk_mode_does_not_require_device_key(
    client: TestClient, tmp_path, monkeypatch
):
    payload_dir = tmp_path / "agent-payload"
    _seed_payload_dir(payload_dir)
    monkeypatch.setattr(settings, "agent_installer_payload_dir", str(payload_dir))
    monkeypatch.setattr(settings, "agent_installer_payload_max_bytes", 10_000_000)

    resp = client.post(
        f"/api/v1/admin/tenants/{DEFAULT_TENANT_ID}/agent-installer",
        json={"enroll_token_kind": "bulk", "max_uses": 25},
    )
    assert resp.status_code == 200, resp.text

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        cfg = zf.read("agent.toml").decode("utf-8")
        assert 'bulk_token_id = "' in cfg
        assert 'bulk_secret = "' in cfg
        assert "enroll_token" not in cfg
