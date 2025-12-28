import os
import platform
from typing import Generator

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from baseliner_server import __version__
from baseliner_server.db.session import SessionLocal

router = APIRouter()


def get_readiness_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/readyz")
def readyz(db: Session = Depends(get_readiness_session)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "reason": "db_unreachable"},
        )
    return {"status": "ok"}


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
