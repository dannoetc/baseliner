import os
import platform
from pathlib import Path
from typing import Generator

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import NoSuchTableError
from sqlalchemy.orm import Session

from baseliner_server import __version__
from baseliner_server.core.config import settings
from baseliner_server.db.session import SessionLocal

router = APIRouter()

_ALEMBIC_CONFIG_PATH = Path(__file__).resolve().parents[3] / "alembic.ini"
_ALEMBIC_SCRIPT_LOCATION = Path(__file__).resolve().parents[3] / "alembic"


def get_readiness_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _load_alembic_script() -> ScriptDirectory:
    config = Config(str(_ALEMBIC_CONFIG_PATH))
    config.set_main_option("script_location", str(_ALEMBIC_SCRIPT_LOCATION))
    return ScriptDirectory.from_config(config)


def _check_db(db: Session) -> dict:
    if not settings.readyz_require_db:
        return {"ok": True, "skipped": True, "reason": "disabled"}

    try:
        db.execute(text("SELECT 1"))
        return {"ok": True}
    except Exception:
        return {"ok": False, "reason": "db_unreachable"}


def _check_alembic(db: Session) -> dict:
    if not settings.readyz_require_alembic:
        return {"ok": True, "skipped": True, "reason": "disabled"}

    try:
        script = _load_alembic_script()
        head_revisions = set(script.get_heads())
        connection = db.connection()
        try:
            context = MigrationContext.configure(connection)
            try:
                current_revisions = set(context.get_current_heads())
            except NoSuchTableError:
                return {"ok": False, "reason": "no_version_table"}
        finally:
            try:
                connection.close()
            except Exception:
                pass

        if not head_revisions:
            return {"ok": False, "reason": "no_head_revision"}

        if not current_revisions:
            return {"ok": False, "reason": "no_applied_revision"}

        if current_revisions == head_revisions:
            return {
                "ok": True,
                "head": sorted(head_revisions),
                "current": sorted(current_revisions),
            }

        return {
            "ok": False,
            "reason": "not_at_head",
            "head": sorted(head_revisions),
            "current": sorted(current_revisions),
        }
    except Exception:
        return {"ok": False, "reason": "alembic_error"}


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/livez")
def livez():
    return {"status": "ok"}


@router.get("/readyz")
def readyz(db: Session = Depends(get_readiness_session)):
    checks = {
        "database": _check_db(db),
        "alembic": _check_alembic(db),
    }

    if all(result.get("ok") for result in checks.values()):
        return {"status": "ok"}

    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "not_ready", "checks": checks},
    )


@router.get("/version")
def version():
    server_version = __version__ if __version__ else "0.0.0-dev"
    git_sha = os.getenv("GIT_SHA") or os.getenv("COMMIT_SHA")
    build_time = os.getenv("BUILD_TIME")

    return {
        "server_version": server_version or "0.0.0-dev",
        "git_sha": git_sha,
        "build_time": build_time,
        "python_version": platform.python_version(),
    }
