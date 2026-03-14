from __future__ import annotations

import os
import sys
import tempfile
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Generator

import pytest
from alembic import command as alembic_command
from alembic.config import Config

# Ensure optional observability endpoints stay enabled during tests.
os.environ.setdefault("METRICS_ENABLED", "true")
os.environ.setdefault("RUN_EMBEDDED_WORKERS", "false")

# Ensure we import the in-repo baseliner_server package rather than any nested clones.
_SERVER_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SERVER_SRC) not in sys.path:
    sys.path.insert(0, str(_SERVER_SRC))

from baseliner_server.api.deps import get_db, hash_admin_key  # noqa: E402
from baseliner_server.api.ops import get_readiness_session  # noqa: E402
from baseliner_server.core.config import settings  # noqa: E402
from baseliner_server.core.tenancy import DEFAULT_TENANT_ID, ensure_default_tenant  # noqa: E402
from baseliner_server.db.base import Base  # noqa: E402
from baseliner_server.db.models import (  # noqa: E402
    AdminKey,
    AdminScope,
    AssignmentMode,
    Device,
    DeviceGroup,
    DeviceGroupMembership,
    Policy,
    PolicyAssignment,
)
from baseliner_server.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402


@asynccontextmanager
async def _test_lifespan(_app):
    yield


app.router.lifespan_context = _test_lifespan


# Ensure admin-key authentication remains enabled across the test suite.
# Some OIDC tests mutate global settings; this autouse fixture prevents leakage
# that would disable admin-key auth for unrelated suites.
@pytest.fixture(autouse=True)
def _force_admin_key_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    from baseliner_server.core.config import settings

    # Ensure admin-key auth is not hard-disabled. Do not override oidc_enabled
    # so OIDC tests can enable it and exercise expected behaviors.
    monkeypatch.setattr(settings, "oidc_required_for_admin", False)


@pytest.fixture()
def db_engine():
    """
    Temp sqlite DB per test. Keeps tests isolated + avoids cross-thread Session sharing.
    """
    fd, path = tempfile.mkstemp(prefix="baseliner_test_", suffix=".db")
    os.close(fd)

    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)

    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    sqlite_url = f"sqlite:///{path}"
    alembic_cfg.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "alembic")
    )
    alembic_cfg.set_main_option("sqlalchemy.url", sqlite_url)

    with engine.begin() as connection:
        # Ensure Alembic stamps the *SQLite* test DB even if DATABASE_URL is set in the environment
        # (e.g., when running tests inside the api container).
        prev_db_url = os.environ.get("DATABASE_URL")
        prev_db_url_lower = os.environ.get("database_url")
        os.environ["DATABASE_URL"] = sqlite_url
        os.environ["database_url"] = sqlite_url
        try:
            alembic_cfg.attributes["connection"] = connection
            alembic_command.stamp(alembic_cfg, "heads")
        finally:
            if prev_db_url is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = prev_db_url
            if prev_db_url_lower is None:
                os.environ.pop("database_url", None)
            else:
                os.environ["database_url"] = prev_db_url_lower

    try:
        yield engine
    finally:
        engine.dispose()
        try:
            Path(path).unlink(missing_ok=True)
        except Exception:
            pass


@pytest.fixture()
def db(db_engine) -> Generator[Session, None, None]:
    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, future=True)
    s = SessionLocal()
    try:
        ensure_default_tenant(s)
        if not s.scalar(select(AdminKey).where(AdminKey.tenant_id == DEFAULT_TENANT_ID)):
            s.add(
                AdminKey(
                    tenant_id=DEFAULT_TENANT_ID,
                    key_hash=hash_admin_key(settings.baseliner_admin_key),
                    scope=AdminScope.superadmin,
                )
            )
            s.flush()
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def _build_client(db_engine, default_headers: dict[str, str]) -> Generator[TestClient, None, None]:
    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, future=True)

    seed_session = SessionLocal()
    try:
        ensure_default_tenant(seed_session)
        if not seed_session.scalar(select(AdminKey).where(AdminKey.tenant_id == DEFAULT_TENANT_ID)):
            seed_session.add(
                AdminKey(
                    tenant_id=DEFAULT_TENANT_ID,
                    key_hash=hash_admin_key(settings.baseliner_admin_key),
                    scope=AdminScope.superadmin,
                )
            )
            seed_session.commit()
    finally:
        seed_session.close()

    def _get_db_override():
        s = SessionLocal()
        try:
            ensure_default_tenant(s)
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db_override

    def _get_readiness_session_override():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_readiness_session] = _get_readiness_session_override

    client = TestClient(app, headers=default_headers)
    try:
        yield client
    finally:
        client.close()
        app.dependency_overrides.clear()


@pytest.fixture()
def client(db_engine) -> Generator[TestClient, None, None]:
    """
    TestClient fixture (generator): overrides deps and clears overrides after test.
    """

    default_headers = {"X-Admin-Key": settings.baseliner_admin_key}
    yield from _build_client(db_engine, default_headers)


@pytest.fixture()
def user_client(db_engine) -> Generator[TestClient, None, None]:
    """TestClient without default admin headers (for OIDC flows)."""

    yield from _build_client(db_engine, {})


@pytest.fixture()
def admin_headers():
    return {"X-Admin-Key": settings.baseliner_admin_key, "X-Tenant-ID": str(DEFAULT_TENANT_ID)}


def build_assignment_ordering_scenario(db: Session):
    base_time = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    device = Device(
        tenant_id=DEFAULT_TENANT_ID,
        device_key="ASSIGN-ORDER",
        hostname="assign-order-host",
        os="windows",
        os_version="10.0",
        arch="x64",
        agent_version="0.1.0",
        tags={},
        enrolled_at=base_time,
        last_seen_at=base_time,
        auth_token_hash="hash",
    )
    db.add(device)
    db.flush()

    group = DeviceGroup(
        tenant_id=DEFAULT_TENANT_ID,
        name="ordering-group",
        description=None,
        is_active=True,
        created_at=base_time,
        updated_at=base_time,
    )
    db.add(group)
    db.flush()

    db.add(
        DeviceGroupMembership(
            tenant_id=DEFAULT_TENANT_ID,
            group_id=group.id,
            device_id=device.id,
            created_at=base_time,
        )
    )

    policy_a = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="Policy-A",
        description="",
        schema_version="1.0",
        is_active=True,
        document={"resources": [{"type": "winget.package", "id": "A", "name": "Policy A"}]},
        created_at=base_time,
        updated_at=base_time,
    )
    policy_b = Policy(
        tenant_id=DEFAULT_TENANT_ID,
        name="Policy-B",
        description="",
        schema_version="1.0",
        is_active=True,
        document={"resources": [{"type": "winget.package", "id": "B", "name": "Policy B"}]},
        created_at=base_time,
        updated_at=base_time,
    )
    db.add_all([policy_a, policy_b])
    db.flush()

    assignment_group_b = PolicyAssignment(
        tenant_id=DEFAULT_TENANT_ID,
        group_id=group.id,
        policy_id=policy_b.id,
        mode=AssignmentMode.enforce,
        priority=100,
        created_at=base_time,
        updated_at=base_time,
        active=True,
    )
    assignment_device_a = PolicyAssignment(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        policy_id=policy_a.id,
        mode=AssignmentMode.enforce,
        priority=100,
        created_at=base_time + timedelta(seconds=20),
        updated_at=base_time + timedelta(seconds=20),
        active=True,
    )
    assignment_device_b_high = PolicyAssignment(
        tenant_id=DEFAULT_TENANT_ID,
        device_id=device.id,
        policy_id=policy_b.id,
        mode=AssignmentMode.enforce,
        priority=200,
        created_at=base_time + timedelta(seconds=30),
        updated_at=base_time + timedelta(seconds=30),
        active=True,
    )
    assignment_group_a_newer = PolicyAssignment(
        tenant_id=DEFAULT_TENANT_ID,
        group_id=group.id,
        policy_id=policy_a.id,
        mode=AssignmentMode.enforce,
        priority=100,
        created_at=base_time + timedelta(seconds=10),
        updated_at=base_time + timedelta(seconds=10),
        active=True,
    )
    db.add_all(
        [
            assignment_group_b,
            assignment_device_a,
            assignment_device_b_high,
            assignment_group_a_newer,
        ]
    )
    db.commit()

    assignments = {
        "group_b": assignment_group_b,
        "device_a": assignment_device_a,
        "device_b_high": assignment_device_b_high,
        "group_a_newer": assignment_group_a_newer,
    }
    expected_order_ids = [
        assignment_device_b_high.id,
        assignment_device_a.id,
        assignment_group_a_newer.id,
        assignment_group_b.id,
    ]
    expected_target_types = [
        "device",
        "device",
        "device_group",
        "device_group",
    ]

    return {
        "device": device,
        "group": group,
        "policies": {"a": policy_a, "b": policy_b},
        "assignments": assignments,
        "assignments_by_id": {a.id: a for a in assignments.values()},
        "expected_order_ids": expected_order_ids,
        "expected_target_types": expected_target_types,
    }


@pytest.fixture()
def assignment_ordering_scenario(db: Session):
    return build_assignment_ordering_scenario(db)
