from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import JSON, Boolean, String, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class CPInstance(Base):
    __tablename__ = "cp_instances"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), nullable=False)
    customer: Mapped[str] = mapped_column(String(256), nullable=False)
    environment: Mapped[str] = mapped_column(String(64), nullable=False)
    region: Mapped[str] = mapped_column(String(64), nullable=False)
    health: Mapped[str] = mapped_column(String(32), nullable=False)
    last_heartbeat: Mapped[str] = mapped_column(String(64), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    last_revision: Mapped[str] = mapped_column(String(128), nullable=False)
    sync_status: Mapped[str] = mapped_column(String(32), nullable=False)
    frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tenant_url: Mapped[str] = mapped_column(String(512), nullable=False)
    metrics_json: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False)
    recent_events_json: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False)
    feed_status_json: Mapped[dict[str, str | None]] = mapped_column(JSON, nullable=False)


class CPLibraryItem(Base):
    __tablename__ = "cp_library_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    support_tier: Mapped[str] = mapped_column(String(32), nullable=False)
    deprecated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    latest_version: Mapped[str] = mapped_column(String(64), nullable=False)
    versions_json: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False)


class CPFeedRevision(Base):
    __tablename__ = "cp_feed_revisions"

    revision: Mapped[str] = mapped_column(String(128), primary_key=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    published_at: Mapped[str] = mapped_column(String(64), nullable=False)
    notes: Mapped[str] = mapped_column(String(2048), nullable=False)
    scripts_count: Mapped[int] = mapped_column(nullable=False)
    software_count: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    signature: Mapped[str] = mapped_column(String(256), nullable=False)
    download_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    scripts_json: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    software_json: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)


class CPAuditEvent(Base):
    __tablename__ = "cp_audit_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    actor: Mapped[str] = mapped_column(String(256), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    instance_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    instance_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)


class CPUser(Base):
    __tablename__ = "cp_users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    email: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    last_active: Mapped[str] = mapped_column(String(64), nullable=False)


class CPApiToken(Base):
    __tablename__ = "cp_api_tokens"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class CPActivity(Base):
    __tablename__ = "cp_activity"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(String(512), nullable=False)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False)
    instance_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    revision: Mapped[str | None] = mapped_column(String(128), nullable=True)
    channel: Mapped[str | None] = mapped_column(String(32), nullable=True)


class ControlPlaneDatabase:
    def __init__(self, database_url: str) -> None:
        self.engine = create_engine(database_url, pool_pre_ping=True)
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

    def create_schema(self) -> None:
        Base.metadata.create_all(self.engine)

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def ping(self) -> bool:
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return True
        except Exception:
            return False
