from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .auth import (
    attach_session_cookie,
    authenticated,
    clear_session_cookie,
    issue_session,
    require_admin_key,
)
from .config import Settings, load_settings
from .data import ControlPlaneState
from .db import ControlPlaneDatabase
from .models import (
    ActivityItem,
    AlertItem,
    ApiTokenInfo,
    AuthLoginPayload,
    AuthStatus,
    CreateRevisionPayload,
    DashboardMetrics,
    DatabaseOverview,
    DeleteInstancePayload,
    DeleteInstanceResult,
    FeedRevision,
    FeedRevisionDetail,
    FreezeRequest,
    InstanceDatabaseStats,
    InstancePlacement,
    InviteUserPayload,
    MoveInstancePayload,
    NodeActionPayload,
    NodeDetail,
    NodeHeartbeatPayload,
    NodeSummary,
    PaginatedAudit,
    PaginatedInstances,
    PaginatedProvisioningJobs,
    ProvisioningJob,
    ProvisioningJobStep,
    ProvisioningReaperStatus,
    ProvisionInstancePayload,
    ProvisionPreflightPayload,
    ProvisionPreflightResult,
    RegisterNodePayload,
    RevisionCreated,
    RolloutConfig,
    RolloutConfigUpdatePayload,
    SettingsInfo,
    SyncRequest,
    UpdateRolePayload,
    UserAccount,
)
from .provisioning import ProvisioningExecutor


def _settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def _state_dep(request: Request) -> ControlPlaneState:
    return request.app.state.cp_state


def create_app() -> FastAPI:
    app = FastAPI(title="Baseliner Control Plane", version=__version__)
    app.state.settings = load_settings()
    app.state.cp_db = ControlPlaneDatabase(app.state.settings.database_url)
    app.state.cp_db.create_schema()
    app.state.cp_state = ControlPlaneState.from_database(
        app.state.cp_db,
        provisioning=ProvisioningExecutor.default(),
        placement_policy=app.state.settings.placement_policy,
        placement_headroom_slots=app.state.settings.placement_headroom_slots,
        node_stale_heartbeat_seconds=app.state.settings.node_stale_heartbeat_seconds,
        seed_fixtures=app.state.settings.seed_fixtures,
        provision_async_enabled=app.state.settings.provision_async_enabled,
        provision_running_timeout_seconds=app.state.settings.provision_running_timeout_seconds,
        provision_reaper_interval_seconds=app.state.settings.provision_reaper_interval_seconds,
        provision_retry_max_attempts=app.state.settings.provision_retry_max_attempts,
        provision_retry_backoff_seconds=app.state.settings.provision_retry_backoff_seconds,
        bootstrap_node_auto_register=app.state.settings.bootstrap_node_auto_register,
        bootstrap_node_name=app.state.settings.bootstrap_node_name,
        bootstrap_node_address=app.state.settings.bootstrap_node_address,
        bootstrap_node_region=app.state.settings.bootstrap_node_region,
        bootstrap_node_max_instances=app.state.settings.bootstrap_node_max_instances,
    )
    app.state.cp_state.provisioning.startup_preflight()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(app.state.settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def api_prefix_compat(request: Request, call_next):  # type: ignore[return-value]
        # Accept reverse proxies that forward /api/* without stripping the prefix.
        scope = request.scope
        path = scope.get("path", "")
        if isinstance(path, str) and path.startswith("/api/"):
            scope["path"] = path[4:] or "/"
        elif path == "/api":
            scope["path"] = "/"
        return await call_next(Request(scope, request.receive))

    return app


app = create_app()


@app.on_event("shutdown")
def shutdown_event() -> None:
    app.state.cp_state.shutdown()


@app.post("/auth/login", response_model=AuthStatus)
def auth_login(
    payload: AuthLoginPayload,
    response: Response,
    settings: Settings = Depends(_settings_dep),
) -> AuthStatus:
    if payload.password != settings.control_admin_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    token, expires_at = issue_session(settings)
    attach_session_cookie(response, token, settings)
    return AuthStatus(authenticated=True, expiresAt=expires_at)


@app.post("/auth/logout", response_model=AuthStatus)
def auth_logout(response: Response) -> AuthStatus:
    clear_session_cookie(response)
    return AuthStatus(authenticated=False, expiresAt=None)


@app.get("/auth/me", response_model=AuthStatus)
def auth_me(request: Request, settings: Settings = Depends(_settings_dep)) -> AuthStatus:
    ok, expires_at = authenticated(request, settings)
    if not ok:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="unauthorized")
    return AuthStatus(authenticated=True, expiresAt=expires_at)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
def readyz(request: Request) -> dict[str, str]:
    if not request.app.state.cp_db.ping():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="database unavailable"
        )
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def metrics(state: ControlPlaneState = Depends(_state_dep)) -> Response:
    return Response(
        content=state.prometheus_metrics(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@app.get(
    "/dashboard/metrics", dependencies=[Depends(require_admin_key)], response_model=DashboardMetrics
)
def dashboard_metrics(state: ControlPlaneState = Depends(_state_dep)) -> DashboardMetrics:
    return state.dashboard_metrics()


@app.get(
    "/dashboard/alerts", dependencies=[Depends(require_admin_key)], response_model=list[AlertItem]
)
def dashboard_alerts(state: ControlPlaneState = Depends(_state_dep)) -> list[AlertItem]:
    return state.dashboard_alerts()


@app.get(
    "/dashboard/activity",
    dependencies=[Depends(require_admin_key)],
    response_model=list[ActivityItem],
)
def dashboard_activity(state: ControlPlaneState = Depends(_state_dep)) -> list[ActivityItem]:
    return state.activities


@app.get(
    "/dashboard/database",
    dependencies=[Depends(require_admin_key)],
    response_model=DatabaseOverview,
)
def dashboard_database(
    refresh: bool = True, state: ControlPlaneState = Depends(_state_dep)
) -> DatabaseOverview:
    return state.database_overview(refresh=refresh)


@app.get(
    "/database/instances",
    dependencies=[Depends(require_admin_key)],
    response_model=list[InstanceDatabaseStats],
)
def database_instances(
    refresh: bool = True, state: ControlPlaneState = Depends(_state_dep)
) -> list[InstanceDatabaseStats]:
    return state.list_instance_databases(refresh=refresh)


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


@app.get(
    "/instances/{instance_id}/placement",
    dependencies=[Depends(require_admin_key)],
    response_model=InstancePlacement,
)
def get_instance_placement(
    instance_id: str, state: ControlPlaneState = Depends(_state_dep)
) -> InstancePlacement:
    placement = state.get_instance_placement(instance_id)
    if placement is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="instance placement not found"
        )
    return placement


@app.get(
    "/instances/{instance_id}/provisioning-job",
    dependencies=[Depends(require_admin_key)],
    response_model=ProvisioningJob | None,
)
def get_instance_provisioning_job(
    instance_id: str, state: ControlPlaneState = Depends(_state_dep)
) -> ProvisioningJob | None:
    return state.get_instance_provisioning_job(instance_id)


@app.post(
    "/instances/{instance_id}/move",
    dependencies=[Depends(require_admin_key)],
    response_model=InstancePlacement,
)
def move_instance(
    instance_id: str,
    payload: MoveInstancePayload,
    state: ControlPlaneState = Depends(_state_dep),
) -> InstancePlacement:
    try:
        placement = state.move_instance(
            instance_id=instance_id,
            target_node_id=payload.targetNodeId,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if placement is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="instance or node not found"
        )
    return placement


@app.post(
    "/instances/preflight",
    dependencies=[Depends(require_admin_key)],
    response_model=ProvisionPreflightResult,
)
def provision_preflight(
    payload: ProvisionPreflightPayload,
    state: ControlPlaneState = Depends(_state_dep),
) -> ProvisionPreflightResult:
    return state.provision_preflight(
        region=payload.region,
        preferred_node_id=payload.preferredNodeId,
    )


@app.post(
    "/instances/provision",
    dependencies=[Depends(require_admin_key)],
    response_model=ProvisioningJob,
)
def provision_instance(
    payload: ProvisionInstancePayload,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> ProvisioningJob:
    try:
        return state.provision_instance(
            slug=payload.slug,
            customer=payload.customer,
            environment=payload.environment,
            region=payload.region,
            channel=payload.channel,
            profile=payload.profile,
            api_image_override=payload.apiImageOverride,
            ui_image_override=payload.uiImageOverride,
            approval_ref=payload.approvalRef,
            idempotency_key=payload.idempotencyKey,
            preferred_node_id=payload.preferredNodeId,
            base_domain=settings.base_domain,
            dry_run=payload.dryRun,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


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


@app.delete(
    "/instances/{instance_id}",
    dependencies=[Depends(require_admin_key)],
    response_model=DeleteInstanceResult,
)
def delete_instance(
    instance_id: str,
    payload: DeleteInstancePayload,
    state: ControlPlaneState = Depends(_state_dep),
) -> DeleteInstanceResult:
    try:
        result = state.delete_instance(
            instance_id=instance_id,
            reason=payload.reason,
            keep_data=payload.keepData,
            keep_database=payload.keepDatabase,
            keep_dns=payload.keepDns,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return DeleteInstanceResult(**result)


@app.get("/nodes", dependencies=[Depends(require_admin_key)], response_model=list[NodeSummary])
def get_nodes(state: ControlPlaneState = Depends(_state_dep)) -> list[NodeSummary]:
    return state.list_nodes()


@app.get("/nodes/{node_id}", dependencies=[Depends(require_admin_key)], response_model=NodeDetail)
def get_node(node_id: str, state: ControlPlaneState = Depends(_state_dep)) -> NodeDetail:
    return state.get_node(node_id)


@app.post("/nodes/register", dependencies=[Depends(require_admin_key)], response_model=NodeDetail)
def register_node(
    payload: RegisterNodePayload, state: ControlPlaneState = Depends(_state_dep)
) -> NodeDetail:
    try:
        return state.register_node(
            name=payload.name,
            address=payload.address,
            region=payload.region,
            max_instances=payload.maxInstances,
            labels=payload.labels,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.post("/nodes/{node_id}/drain", dependencies=[Depends(require_admin_key)])
def drain_node(
    node_id: str, payload: NodeActionPayload, state: ControlPlaneState = Depends(_state_dep)
) -> dict[str, str]:
    state.drain_node(node_id=node_id, reason=payload.reason)
    return {"status": "updated"}


@app.post("/nodes/{node_id}/activate", dependencies=[Depends(require_admin_key)])
def activate_node(
    node_id: str, payload: NodeActionPayload, state: ControlPlaneState = Depends(_state_dep)
) -> dict[str, str]:
    state.activate_node(node_id=node_id, reason=payload.reason)
    return {"status": "updated"}


@app.post("/nodes/{node_id}/decommission", dependencies=[Depends(require_admin_key)])
def decommission_node(
    node_id: str, payload: NodeActionPayload, state: ControlPlaneState = Depends(_state_dep)
) -> dict[str, str]:
    state.decommission_node(node_id=node_id, reason=payload.reason)
    return {"status": "updated"}


@app.post(
    "/nodes/{node_id}/heartbeat",
    dependencies=[Depends(require_admin_key)],
    response_model=NodeDetail,
)
def heartbeat_node(
    node_id: str,
    payload: NodeHeartbeatPayload,
    state: ControlPlaneState = Depends(_state_dep),
) -> NodeDetail:
    node = state.heartbeat_node(
        node_id=node_id,
        cpu_allocatable_millicores=payload.cpuAllocatableMillicores,
        cpu_used_millicores=payload.cpuUsedMillicores,
        memory_allocatable_mb=payload.memoryAllocatableMb,
        memory_used_mb=payload.memoryUsedMb,
        disk_allocatable_gb=payload.diskAllocatableGb,
        disk_used_gb=payload.diskUsedGb,
        instance_count=payload.instanceCount,
    )
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="node not found")
    return node


@app.get("/library/{item_type}", dependencies=[Depends(require_admin_key)])
def get_library(item_type: str, state: ControlPlaneState = Depends(_state_dep)):
    return state.library(item_type)


@app.get("/library/{item_type}/{item_id}", dependencies=[Depends(require_admin_key)])
def get_library_detail(
    item_type: str, item_id: str, state: ControlPlaneState = Depends(_state_dep)
):
    return state.library_detail(item_type, item_id)


@app.get(
    "/feed/revisions", dependencies=[Depends(require_admin_key)], response_model=list[FeedRevision]
)
def get_revisions(
    channel: str | None = None, state: ControlPlaneState = Depends(_state_dep)
) -> list[FeedRevision]:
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
def publish_revision(
    revision: str, state: ControlPlaneState = Depends(_state_dep)
) -> dict[str, str]:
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


@app.get(
    "/provisioning/jobs",
    dependencies=[Depends(require_admin_key)],
    response_model=PaginatedProvisioningJobs,
)
def get_provisioning_jobs(
    page: int = 1,
    pageSize: int = 20,
    state: ControlPlaneState = Depends(_state_dep),
) -> PaginatedProvisioningJobs:
    return state.list_provisioning_jobs(page=page, page_size=pageSize)


@app.get(
    "/provisioning/jobs/{job_id}",
    dependencies=[Depends(require_admin_key)],
    response_model=ProvisioningJob,
)
def get_provisioning_job(
    job_id: str, state: ControlPlaneState = Depends(_state_dep)
) -> ProvisioningJob:
    return state.get_provisioning_job(job_id)


@app.get(
    "/provisioning/jobs/{job_id}/steps",
    dependencies=[Depends(require_admin_key)],
    response_model=list[ProvisioningJobStep],
)
def get_provisioning_job_steps(
    job_id: str,
    state: ControlPlaneState = Depends(_state_dep),
) -> list[ProvisioningJobStep]:
    return state.get_provisioning_job_steps(job_id)


@app.post(
    "/provisioning/jobs/{job_id}/retry",
    dependencies=[Depends(require_admin_key)],
    response_model=ProvisioningJob,
)
def retry_provisioning_job(
    job_id: str, state: ControlPlaneState = Depends(_state_dep)
) -> ProvisioningJob:
    return state.retry_provisioning_job(job_id)


@app.post(
    "/provisioning/jobs/{job_id}/cancel",
    dependencies=[Depends(require_admin_key)],
    response_model=ProvisioningJob,
)
def cancel_provisioning_job(
    job_id: str, state: ControlPlaneState = Depends(_state_dep)
) -> ProvisioningJob:
    try:
        return state.cancel_provisioning_job(job_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@app.get(
    "/provisioning/reaper",
    dependencies=[Depends(require_admin_key)],
    response_model=ProvisioningReaperStatus,
)
def get_provisioning_reaper_status(
    state: ControlPlaneState = Depends(_state_dep),
) -> ProvisioningReaperStatus:
    return state.provisioning_reaper_status()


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


@app.get(
    "/settings/rollout",
    dependencies=[Depends(require_admin_key)],
    response_model=RolloutConfig,
)
def get_rollout_config(state: ControlPlaneState = Depends(_state_dep)) -> RolloutConfig:
    return state.get_rollout_config()


@app.put(
    "/settings/rollout",
    dependencies=[Depends(require_admin_key)],
    response_model=RolloutConfig,
)
def update_rollout_config(
    payload: RolloutConfigUpdatePayload,
    state: ControlPlaneState = Depends(_state_dep),
) -> RolloutConfig:
    return state.update_rollout_config(
        stable_api_image=payload.stable.apiImage,
        stable_ui_image=payload.stable.uiImage,
        beta_api_image=payload.beta.apiImage,
        beta_ui_image=payload.beta.uiImage,
    )
