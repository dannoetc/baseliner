from baseliner_server import __version__
from baseliner_server.api import ops
from baseliner_server.main import app


def test_healthz_ok(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_livez_ok(client):
    response = client.get("/livez")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version_ok(client):
    response = client.get("/version")
    assert response.status_code == 200
    data = response.json()
    assert data["server_version"] == __version__
    for key in ["git_sha", "build_time", "python_version"]:
        assert key in data


def test_readyz_ok(client):
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz_db_down(client):
    def _failing_session():
        class _Session:
            def execute(self, *_args, **_kwargs):
                raise RuntimeError("db unreachable")

            def close(self):
                pass

        yield _Session()

    app.dependency_overrides[ops.get_readiness_session] = _failing_session
    try:
        response = client.get("/readyz")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "not_ready"
        assert body["checks"]["database"]["ok"] is False
        assert body["checks"]["database"]["reason"] == "db_unreachable"
    finally:
        app.dependency_overrides.pop(ops.get_readiness_session, None)


def test_readyz_alembic_out_of_date(client, monkeypatch):
    monkeypatch.setattr(
        ops,
        "_check_alembic",
        lambda _db: {"ok": False, "reason": "not_at_head"},
    )

    response = client.get("/readyz")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["alembic"]["ok"] is False
    assert body["checks"]["alembic"]["reason"] == "not_at_head"
