from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from baseliner_server.core.config import settings


def _is_sqlite(url: str) -> bool:
    return str(url).startswith("sqlite")


def _engine_kwargs() -> dict:
    database_url = settings.database_url
    if _is_sqlite(database_url):
        return {
            "future": True,
            "pool_pre_ping": True,
            "connect_args": {"check_same_thread": False},
        }
    return {
        "future": True,
        "pool_pre_ping": True,
        "pool_size": max(1, int(settings.database_pool_size)),
        "max_overflow": max(0, int(settings.database_max_overflow)),
        "pool_timeout": max(1, int(settings.database_pool_timeout_seconds)),
        "pool_recycle": max(30, int(settings.database_pool_recycle_seconds)),
    }


engine = create_engine(settings.database_url, **_engine_kwargs())


def _configure_connection(dbapi_connection, _connection_record) -> None:
    if _is_sqlite(settings.database_url):
        return
    timeout_ms = settings.database_statement_timeout_ms
    if timeout_ms is None or int(timeout_ms) <= 0:
        return
    cursor = None
    try:
        cursor = dbapi_connection.cursor()
        cursor.execute(f"SET statement_timeout = {int(timeout_ms)}")
    finally:
        if cursor is not None:
            try:
                cursor.close()
            except Exception:
                pass


event.listen(engine, "connect", _configure_connection)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
