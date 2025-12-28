from baseliner_server import __version__
from baseliner_server.api.ops import get_readiness_session
from baseliner_server.main import app


def test_healthz_ok(client):
    response = client.get("/healthz")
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

    app.dependency_overrides[get_readiness_session] = _failing_session
    try:
        response = client.get("/readyz")
        assert response.status_code == 503
        assert response.json() == {
            "status": "not_ready",
            "reason": "db_unreachable",
        }
    finally:
        app.dependency_overrides.pop(get_readiness_session, None)
