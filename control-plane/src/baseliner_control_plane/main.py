from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .auth import require_admin_key
from .config import Settings, load_settings
from .db import ControlPlaneDatabase
from .data import ControlPlaneState
from .models import (
    ActivityItem,
    AlertItem,
    ApiTokenInfo,
    CreateRevisionPayload,
    DashboardMetrics,
    FeedRevision,
    FeedRevisionDetail,
    FreezeRequest,
    InviteUserPayload,
    PaginatedAudit,
    PaginatedInstances,
    RevisionCreated,
    SettingsInfo,
    SyncRequest,
    UpdateRolePayload,
    UserAccount,
)


def _settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def _state_dep(request: Request) -> ControlPlaneState:
    return request.app.state.cp_state


app = FastAPI(title="Baseliner Control Plane", version=__version__)
app.state.settings = load_settings()
app.state.cp_db = ControlPlaneDatabase(app.state.settings.database_url)
app.state.cp_db.create_schema()
app.state.cp_state = ControlPlaneState.from_database(app.state.cp_db)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(app.state.settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
def readyz(request: Request) -> dict[str, str]:
    if not request.app.state.cp_db.ping():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database unavailable")
    return {"status": "ready"}


@app.get("/dashboard/metrics", dependencies=[Depends(require_admin_key)], response_model=DashboardMetrics)
def dashboard_metrics(state: ControlPlaneState = Depends(_state_dep)) -> DashboardMetrics:
    return state.dashboard_metrics()


@app.get("/dashboard/alerts", dependencies=[Depends(require_admin_key)], response_model=list[AlertItem])
def dashboard_alerts(state: ControlPlaneState = Depends(_state_dep)) -> list[AlertItem]:
    return state.dashboard_alerts()


@app.get("/dashboard/activity", dependencies=[Depends(require_admin_key)], response_model=list[ActivityItem])
def dashboard_activity(state: ControlPlaneState = Depends(_state_dep)) -> list[ActivityItem]:
    return state.activities


@app.get("/instances", dependencies=[Depends(require_admin_key)], response_model=PaginatedInstances)
def get_instances(
    search: str | None = None,
    health: str | None = None,
    syncStatus: str | None = None,
    channel: str | None = None,
    region: str | None = None,
    page: int = 1,
    pageSize: int = 10,
    state: ControlPlaneState = Depends(_state_dep),
) -> PaginatedInstances:
    items, total = state.get_instances(
        search=search,
        health=health,
        sync_status=syncStatus,
        channel=channel,
        region=region,
        page=page,
        page_size=pageSize,
    )
    return PaginatedInstances(items=items, total=total)


@app.get(
    "/instances/{instance_id}",
    dependencies=[Depends(require_admin_key)],
)
def get_instance(instance_id: str, state: ControlPlaneState = Depends(_state_dep)):
    return state.get_instance(instance_id)


@app.post("/instances/{instance_id}/sync", dependencies=[Depends(require_admin_key)])
def trigger_sync(
    instance_id: str, payload: SyncRequest, state: ControlPlaneState = Depends(_state_dep)
) -> dict[str, str]:
    state.trigger_sync(instance_id=instance_id, reason=payload.reason, force=payload.force)
    return {"status": "accepted"}


@app.post("/instances/{instance_id}/freeze", dependencies=[Depends(require_admin_key)])
def set_freeze(
    instance_id: str, payload: FreezeRequest, state: ControlPlaneState = Depends(_state_dep)
) -> dict[str, str]:
    state.set_freeze(instance_id=instance_id, frozen=payload.frozen, reason=payload.reason)
    return {"status": "updated"}


@app.get("/library/{item_type}", dependencies=[Depends(require_admin_key)])
def get_library(item_type: str, state: ControlPlaneState = Depends(_state_dep)):
    return state.library(item_type)


@app.get("/library/{item_type}/{item_id}", dependencies=[Depends(require_admin_key)])
def get_library_detail(item_type: str, item_id: str, state: ControlPlaneState = Depends(_state_dep)):
    return state.library_detail(item_type, item_id)


@app.get("/feed/revisions", dependencies=[Depends(require_admin_key)], response_model=list[FeedRevision])
def get_revisions(channel: str | None = None, state: ControlPlaneState = Depends(_state_dep)) -> list[FeedRevision]:
    return state.revisions(channel)


@app.get(
    "/feed/revisions/{channel}/{revision}",
    dependencies=[Depends(require_admin_key)],
    response_model=FeedRevisionDetail,
)
def get_revision_detail(
    channel: str, revision: str, state: ControlPlaneState = Depends(_state_dep)
) -> FeedRevisionDetail:
    return state.revision_detail(channel=channel, revision=revision)


@app.post(
    "/feed/revisions",
    dependencies=[Depends(require_admin_key)],
    response_model=RevisionCreated,
)
def create_revision(
    payload: CreateRevisionPayload, state: ControlPlaneState = Depends(_state_dep)
) -> RevisionCreated:
    revision = state.create_revision(
        channel=payload.channel,
        notes=payload.notes,
        scripts_count=len(payload.scripts),
        software_count=len(payload.software),
    )
    return RevisionCreated(revision=revision)


@app.post("/feed/revisions/{revision}/publish", dependencies=[Depends(require_admin_key)])
def publish_revision(revision: str, state: ControlPlaneState = Depends(_state_dep)) -> dict[str, str]:
    state.publish_revision(revision)
    return {"status": "published"}


@app.get("/audit", dependencies=[Depends(require_admin_key)], response_model=PaginatedAudit)
def get_audit(
    search: str | None = None,
    action: str | None = None,
    instance: str | None = None,
    page: int = 1,
    pageSize: int = 10,
    state: ControlPlaneState = Depends(_state_dep),
) -> PaginatedAudit:
    items, total = state.audit(
        search=search,
        action=action,
        instance=instance,
        page=page,
        page_size=pageSize,
    )
    return PaginatedAudit(items=items, total=total)


@app.get("/users", dependencies=[Depends(require_admin_key)], response_model=list[UserAccount])
def get_users(state: ControlPlaneState = Depends(_state_dep)) -> list[UserAccount]:
    return list(state.users.values())


@app.post("/users/invite", dependencies=[Depends(require_admin_key)])
def invite_user(
    payload: InviteUserPayload, state: ControlPlaneState = Depends(_state_dep)
) -> dict[str, str]:
    state.invite_user(name=payload.name, email=payload.email, role=payload.role)
    return {"status": "invited"}


@app.post("/users/{user_id}/role", dependencies=[Depends(require_admin_key)])
def update_user_role(
    user_id: str, payload: UpdateRolePayload, state: ControlPlaneState = Depends(_state_dep)
) -> dict[str, str]:
    state.update_user_role(user_id=user_id, role=payload.role)
    return {"status": "updated"}


@app.get("/settings", dependencies=[Depends(require_admin_key)], response_model=SettingsInfo)
def get_settings(
    settings: Settings = Depends(_settings_dep), state: ControlPlaneState = Depends(_state_dep)
) -> SettingsInfo:
    return state.settings(
        app_name=settings.app_name,
        environment=settings.environment,
        region=settings.region,
        version=__version__,
    )


@app.get(
    "/settings/api-tokens",
    dependencies=[Depends(require_admin_key)],
    response_model=list[ApiTokenInfo],
)
def get_api_tokens(
    settings: Settings = Depends(_settings_dep), state: ControlPlaneState = Depends(_state_dep)
) -> list[ApiTokenInfo]:
    if not settings.api_tokens_enabled:
        return []
    return state.api_tokens
