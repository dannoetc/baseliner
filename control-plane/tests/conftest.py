from __future__ import annotations

from pathlib import Path

import pytest
from baseliner_control_plane.config import Settings
from baseliner_control_plane.data import ControlPlaneState
from baseliner_control_plane.db import ControlPlaneDatabase
from baseliner_control_plane.main import create_app
from baseliner_control_plane.provisioning import ProvisioningExecutor


@pytest.fixture
def cp_app(tmp_path: Path):
    app = create_app()
    db_url = f"sqlite:///{tmp_path / 'cp-test.db'}"
    app.state.settings = Settings(
        control_admin_key="change-me-control",
        app_name="Baseliner Control Plane",
        environment="test",
        region="us-east-1",
        base_domain="baseliner.online",
        database_url=db_url,
        cors_origins=("http://localhost:5174",),
        api_tokens_enabled=False,
    )
    app.state.cp_db = ControlPlaneDatabase(db_url)
    app.state.cp_db.create_schema()
    app.state.cp_state = ControlPlaneState.from_database(
        app.state.cp_db,
        provisioning=ProvisioningExecutor.default(),
    )
    return app


@pytest.fixture
def cp_state(cp_app) -> ControlPlaneState:
    return cp_app.state.cp_state


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"X-Control-Admin-Key": "change-me-control"}
