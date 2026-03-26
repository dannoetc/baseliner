from __future__ import annotations

import os

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from . import __version__
from .auth import (
    OIDC_STATE_COOKIE_NAME,
    attach_oidc_state_cookie,
    attach_session_cookie,
    authenticated,
    clear_oidc_state_cookie,
    clear_session_cookie,
    generate_nonce,
    generate_pkce_pair,
    issue_oidc_state,
    issue_session,
    request_actor,
    require_admin_key,
    session_claims,
    verify_oidc_state,
)
from .config import Settings, load_settings
from .data import AccessPrincipal, ControlPlaneState
from .db import ControlPlaneDatabase
from .models import (
    ActivityItem,
    AddSoftwareValidationEvidencePayload,
    AlertItem,
    ApiTokenInfo,
    AuthLoginPayload,
    AuthStatus,
    ConnectIntegrationPayload,
    ConnectIntegrationResult,
    CreateIntegrationConnectionPayload,
    CreateIntegrationTicketPayload,
    CreateLibraryItemPayload,
    CreateLibraryVersionPayload,
    CreateNodeOnboardingTokenPayload,
    CreateRevisionPayload,
    DashboardMetrics,
    DatabaseOverview,
    DeleteInstancePayload,
    DeleteInstanceResult,
    EnableInstanceKeycloakPayload,
    EnableInstanceKeycloakResult,
    EntitlementsPayload,
    EnvironmentSyncRequest,
    EnvironmentSyncResult,
    FeedChannel,
    FeedReleaseStatus,
    FeedRevision,
    FeedRevisionDetail,
    FeedRevisionVerifyResult,
    FreezeRequest,
    InstanceComplianceReportExportPayload,
    InstanceDatabaseStats,
    InstanceDetail,
    InstancePlacement,
    IntegrationConnection,
    IntegrationConnectionHealth,
    IntegrationProvider,
    IntegrationSyncRun,
    InviteUserPayload,
    LibraryImpactSummary,
    LibraryItem,
    MoveInstancePayload,
    NodeActionPayload,
    NodeDetail,
    NodeHeartbeatPayload,
    NodeOnboardingTokenResponse,
    NodeOnboardingTokenSummary,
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
    PublishRevisionPayload,
    PublishRevisionPreflight,
    RegisterNodeOnboardingPayload,
    RegisterNodePayload,
    ReleaseRevisionPayload,
    RevisionCreated,
    RolloutConfig,
    RolloutConfigUpdatePayload,
    ScriptValidationPayload,
    ScriptValidationResult,
    SetLibraryLatestPayload,
    SettingsInfo,
    SoftwareValidationHistory,
    SoftwareValidationQueueItem,
    SoftwareValidationRecord,
    SupportGrantCreatePayload,
    SupportGrantDecisionPayload,
    SyncRequest,
    TriggerIntegrationSyncPayload,
    UpdateInstanceMetadataPayload,
    UpdateLibraryItemPayload,
    UpdateRolePayload,
    UpdateSoftwareValidationPayload,
    UserAccount,
)
from .oidc import OIDCError, build_authorization_url, exchange_code_for_tokens, fetch_userinfo
from .provisioning import ProvisioningExecutor

_SECURITY_HEADERS_CSP = (
    "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)
_SECURITY_HEADERS_PERMISSIONS_POLICY = (
    "accelerometer=(), camera=(), geolocation=(), gyroscope=(), "
    "magnetometer=(), microphone=(), payment=(), usb=()"
)


def _settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def _state_dep(request: Request) -> ControlPlaneState:
    return request.app.state.cp_state


def _request_actor(request: Request | None, settings: Settings | None) -> str:
    if request is None or settings is None:
        return "operator@local"
    return request_actor(request, settings)


def _principal_context(
    request: Request | None, settings: Settings | None, state: ControlPlaneState | None
) -> AccessPrincipal | None:
    if request is None or settings is None or state is None:
        return None
    header_key = request.headers.get("X-Control-Admin-Key", "").strip()
    claims = session_claims(request, settings)
    has_oidc_claims = bool(
        claims.get("email") or claims.get("role") or claims.get("org_id") or claims.get("org_type")
    )
    via_admin_key = bool(
        header_key and header_key == settings.control_admin_key and not has_oidc_claims
    )
    actor = _request_actor(request, settings)
    email = claims.get("email") if claims else None
    role = str(claims.get("role") or "").strip()
    org_id = str(claims.get("org_id") or "").strip()
    org_type = str(claims.get("org_type") or "").strip()
    if not via_admin_key and role and org_id and org_type:
        return AccessPrincipal(
            actor=actor,
            email=str(email or ""),
            role=role,
            org_id=org_id,
            org_type=org_type,
            via_admin_key=False,
        )
    return state.resolve_access_principal(
        actor=actor,
        email=email,
        via_admin_key=via_admin_key,
    )


def _require_provider_superadmin(principal: AccessPrincipal | None) -> None:
    if principal is None:
        return
    if principal.org_type == "provider" and principal.role == "provider_superadmin":
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN, detail="provider superadmin required"
    )


def _render_node_bootstrap_script(
    *,
    control_api_base_url: str,
    onboarding_token: str,
    region: str,
    max_instances: int,
    labels: dict[str, str],
    bootstrap_node_name: str | None,
    k3s_url: str | None,
    k3s_token: str | None,
    k3s_node_name: str | None,
) -> str:
    defaults = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
    node_name_hint = (bootstrap_node_name or "").strip()
    k3s_url_hint = (k3s_url or "").strip()
    k3s_token_hint = (k3s_token or "").strip()
    k3s_node_name_hint = (k3s_node_name or "").strip()
    return f"""#!/usr/bin/env bash
set -euo pipefail

CONTROL_API_BASE_URL="{control_api_base_url.rstrip("/")}"
ONBOARDING_TOKEN="{onboarding_token}"
REGION="{region}"
MAX_INSTANCES="{max_instances}"
DEFAULT_LABELS="{defaults}"
BOOTSTRAP_NODE_NAME="{node_name_hint}"
K3S_URL_HINT="{k3s_url_hint}"
K3S_TOKEN_HINT="{k3s_token_hint}"
K3S_NODE_NAME_HINT="{k3s_node_name_hint}"

if ! command -v curl >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -y && sudo apt-get install -y curl
  else
    echo "curl is required" >&2
    exit 1
  fi
fi

if ! command -v jq >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -y && sudo apt-get install -y jq
  else
    echo "jq is required" >&2
    exit 1
  fi
fi

HOST_ROLE_FILE="${{HOST_ROLE_FILE:-/etc/default/baseliner-host-role}}"
HOST_ROLE_VALUE="${{HOST_ROLE_VALUE:-worker}}"
echo "[onboarding] Marking host role as '$HOST_ROLE_VALUE' in $HOST_ROLE_FILE"
sudo mkdir -p "$(dirname "$HOST_ROLE_FILE")"
if sudo test -f "$HOST_ROLE_FILE" && sudo grep -q '^BASELINER_HOST_ROLE=' "$HOST_ROLE_FILE"; then
  sudo sed -i "s/^BASELINER_HOST_ROLE=.*/BASELINER_HOST_ROLE=$HOST_ROLE_VALUE/" "$HOST_ROLE_FILE"
else
  printf 'BASELINER_HOST_ROLE=%s\n' "$HOST_ROLE_VALUE" | sudo tee "$HOST_ROLE_FILE" >/dev/null
fi

K3S_URL="${{K3S_URL:-$K3S_URL_HINT}}"
K3S_TOKEN="${{K3S_TOKEN:-$K3S_TOKEN_HINT}}"
K3S_NODE_NAME="${{K3S_NODE_NAME:-$K3S_NODE_NAME_HINT}}"
K3S_PRIVATE_IP="${{K3S_PRIVATE_IP:-}}"
K3S_PRIVATE_IFACE="${{K3S_PRIVATE_IFACE:-}}"

if [ -n "$K3S_URL" ] && ([ -z "$K3S_PRIVATE_IP" ] || [ -z "$K3S_PRIVATE_IFACE" ]); then
  K3S_URL_HOST="$(printf '%s' "$K3S_URL" | sed -E 's#^https?://##; s#/.*$##; s/:.*$//')"
  if [ -n "$K3S_URL_HOST" ]; then
    k3s_route="$(ip -4 route get "$K3S_URL_HOST" 2>/dev/null || true)"
    if [ -n "$k3s_route" ]; then
      if [ -z "$K3S_PRIVATE_IFACE" ]; then
        K3S_PRIVATE_IFACE="$(printf '%s' "$k3s_route" | awk '{{for(i=1;i<=NF;i++) if($i=="dev"){{print $(i+1); exit}}}}')"
      fi
      if [ -z "$K3S_PRIVATE_IP" ]; then
        K3S_PRIVATE_IP="$(printf '%s' "$k3s_route" | awk '{{for(i=1;i<=NF;i++) if($i=="src"){{print $(i+1); exit}}}}')"
      fi
    fi
  fi
fi

if [ -n "$K3S_URL" ] && [ -n "$K3S_TOKEN" ]; then
  if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q '^Status: active'; then
    echo "[onboarding] Opening UDP/8472 in UFW for flannel..."
    sudo ufw allow 8472/udp >/dev/null || true
  fi

  install_k3s_exec="agent"
  if [ -n "$K3S_NODE_NAME" ]; then
    install_k3s_exec="$install_k3s_exec --node-name $K3S_NODE_NAME"
  fi
  if [ -n "$K3S_PRIVATE_IP" ]; then
    install_k3s_exec="$install_k3s_exec --node-ip $K3S_PRIVATE_IP"
  fi
  if [ -n "$K3S_PRIVATE_IFACE" ]; then
    install_k3s_exec="$install_k3s_exec --flannel-iface $K3S_PRIVATE_IFACE"
  fi

  echo "[onboarding] Ensuring k3s agent is installed with exec args: $install_k3s_exec"
  if command -v k3s >/dev/null 2>&1; then
    echo "[onboarding] k3s already installed; reconciling systemd config."
    curl -sfL https://get.k3s.io | INSTALL_K3S_SKIP_DOWNLOAD=true INSTALL_K3S_EXEC="$install_k3s_exec" K3S_URL="$K3S_URL" K3S_TOKEN="$K3S_TOKEN" sh -
  else
    curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="$install_k3s_exec" K3S_URL="$K3S_URL" K3S_TOKEN="$K3S_TOKEN" sh -
  fi
fi

NODE_NAME="${{NODE_NAME:-$BOOTSTRAP_NODE_NAME}}"
if [ -z "$NODE_NAME" ]; then
  NODE_NAME="$(hostname -s)"
fi

NODE_ADDRESS="${{NODE_ADDRESS:-}}"
if [ -z "$NODE_ADDRESS" ] && [ -n "$K3S_PRIVATE_IP" ]; then
  NODE_ADDRESS="$K3S_PRIVATE_IP"
fi
if [ -z "$NODE_ADDRESS" ]; then
  NODE_ADDRESS="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{{for(i=1;i<=NF;i++) if($i==\"src\"){{print $(i+1); exit}}}}')"
fi
if [ -z "$NODE_ADDRESS" ]; then
  NODE_ADDRESS="$(hostname -I | awk '{{print $1}}')"
fi
if [ -z "$NODE_ADDRESS" ]; then
  echo "Could not determine NODE_ADDRESS. Set NODE_ADDRESS=<ip> and rerun." >&2
  exit 1
fi

LABELS_JSON='{{}}'
if [ -n "$DEFAULT_LABELS" ]; then
  OLDIFS="$IFS"; IFS=','; for pair in $DEFAULT_LABELS; do
    IFS="$OLDIFS"
    key="${{pair%%=*}}"
    val="${{pair#*=}}"
    [ -n "$key" ] || continue
    LABELS_JSON="$(printf '%s' "$LABELS_JSON" | jq --arg k "$key" --arg v "$val" '. + {{($k): $v}}')"
  done
  IFS="$OLDIFS"
fi
LABELS_JSON="$(printf '%s' "$LABELS_JSON" | jq '. + {{"provider":"manual","os":"linux","onboarded_by":"bootstrap-script"}}')"

payload="$(jq -n --arg token "$ONBOARDING_TOKEN" --arg name "$NODE_NAME" --arg address "$NODE_ADDRESS" --argjson labels "$LABELS_JSON" '{{token:$token,name:$name,address:$address,labels:$labels}}')"

echo "[onboarding] Registering node $NODE_NAME ($NODE_ADDRESS)..."
response="$(curl -fsS -X POST "$CONTROL_API_BASE_URL/nodes/onboarding/register" -H 'Content-Type: application/json' -d "$payload")"
node_id="$(printf '%s' "$response" | jq -r '.id')"
status="$(printf '%s' "$response" | jq -r '.status')"

echo "[onboarding] Registered node_id=$node_id status=$status"
echo "[onboarding] Next: run validation checks, then activate in control plane when ready."
"""


def _bool_env(name: str) -> bool | None:
    raw = os.getenv(name)
    if raw is None:
        return None
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _api_docs_enabled(environment: str) -> bool:
    explicit = _bool_env("CONTROL_API_DOCS_ENABLED")
    if explicit is not None:
        return explicit
    return environment.strip().lower() in {"dev", "development", "test", "ci", "local"}


def create_app() -> FastAPI:
    settings = load_settings()
    docs_enabled = _api_docs_enabled(settings.environment)
    app = FastAPI(
        title="Baseliner Control Plane",
        version=__version__,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
    )
    app.state.settings = settings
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
        control_action_mode=app.state.settings.control_action_mode,
        control_tenant_admin_key=app.state.settings.control_tenant_admin_key,
        control_tenant_api_timeout_seconds=app.state.settings.control_tenant_api_timeout_seconds,
        control_tenant_api_verify_tls=app.state.settings.control_tenant_api_verify_tls,
        control_tenant_api_origin=app.state.settings.control_tenant_api_origin,
        control_integrations_stub_mode=app.state.settings.control_integrations_stub_mode,
        feed_public_base_url=app.state.settings.control_feed_public_base_url,
        feed_local_export_dir=app.state.settings.control_feed_local_export_dir,
        feed_private_key=app.state.settings.control_feed_private_key,
        feed_gcs_bucket=app.state.settings.control_feed_gcs_bucket,
        feed_gcs_prefix=app.state.settings.control_feed_gcs_prefix,
        feed_gcs_project=app.state.settings.control_feed_gcs_project,
        feed_gcs_impersonate_service_account=(
            app.state.settings.control_feed_gcs_impersonate_service_account
        ),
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
    async def security_headers(request: Request, call_next):  # type: ignore[return-value]
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", _SECURITY_HEADERS_CSP)
        response.headers.setdefault("Permissions-Policy", _SECURITY_HEADERS_PERMISSIONS_POLICY)
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
        return response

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

    # Tests build isolated app instances via create_app(); register queue route
    # here so those instances expose the same endpoint contract.
    @app.get(
        "/library/software/validation/queue",
        dependencies=[Depends(require_admin_key)],
        response_model=list[SoftwareValidationQueueItem],
    )
    def _software_validation_queue_route(
        status: str | None = None,
        search: str | None = None,
        state: ControlPlaneState = Depends(_state_dep),
    ) -> list[SoftwareValidationQueueItem]:
        return get_software_validation_queue(status=status, search=search, state=state)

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
    if settings.control_oidc_enabled:
        raise HTTPException(
            status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
            detail="password login disabled when oidc is enabled",
        )
    if payload.password != settings.control_admin_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    token, expires_at = issue_session(
        settings,
        claims={
            "actor": "admin-key",
            "display_name": "Admin Key",
            "email": "admin-key@local",
            "role": "provider_superadmin",
            "org_id": "org-provider",
            "org_type": "provider",
        },
    )
    attach_session_cookie(response, token, settings)
    return AuthStatus(authenticated=True, expiresAt=expires_at)


@app.get("/auth/login")
def auth_oidc_login(
    response: Response,
    settings: Settings = Depends(_settings_dep),
    next_path: str | None = Query(default=None, alias="next"),
) -> RedirectResponse:
    if not settings.control_oidc_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="oidc is disabled")

    verifier, code_challenge = generate_pkce_pair()
    nonce = generate_nonce()
    state_token, _, _ = issue_oidc_state(
        settings, next_path=next_path, code_verifier=verifier, nonce=nonce
    )
    try:
        location = build_authorization_url(
            settings, state=state_token, nonce=nonce, code_challenge=code_challenge
        )
    except OIDCError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    redirect = RedirectResponse(url=location, status_code=status.HTTP_302_FOUND)
    attach_oidc_state_cookie(redirect, state_token, settings)
    return redirect


@app.get("/auth/callback")
def auth_oidc_callback(
    request: Request,
    settings: Settings = Depends(_settings_dep),
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if not settings.control_oidc_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="oidc is disabled")
    if error:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=error)
    if not code or not state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="missing oauth callback"
        )

    parsed_state = verify_oidc_state(state, settings)
    if parsed_state is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="expired oauth state")
    cookie_state = request.cookies.get(OIDC_STATE_COOKIE_NAME)
    # Some browsers/providers may drop the transient state cookie on cross-site
    # redirect hops. Accept a missing cookie when the signed state is valid, but
    # still reject an explicit mismatch.
    if cookie_state is not None and cookie_state != state:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid oauth state")

    try:
        tokens = exchange_code_for_tokens(
            settings, code=code, code_verifier=parsed_state["verifier"]
        )
        access_token = tokens.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise OIDCError("oidc token response missing access_token")
        userinfo = fetch_userinfo(settings, access_token=access_token)
    except OIDCError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    actor = (
        str(userinfo.get("preferred_username", "")).strip()
        or str(userinfo.get("email", "")).strip()
        or str(userinfo.get("sub", "")).strip()
    )
    display_name = (
        str(userinfo.get("name", "")).strip()
        or str(userinfo.get("preferred_username", "")).strip()
        or actor
    )
    email = str(userinfo.get("email", "")).strip()
    claims = {"actor": actor, "display_name": display_name, "email": email}
    principal = request.app.state.cp_state.resolve_access_principal(
        actor=actor,
        email=email,
        via_admin_key=False,
    )
    claims["role"] = principal.role
    claims["org_id"] = principal.org_id
    claims["org_type"] = principal.org_type

    session_token, _ = issue_session(settings, claims=claims)
    redirect = RedirectResponse(url=parsed_state["next"], status_code=status.HTTP_302_FOUND)
    attach_session_cookie(redirect, session_token, settings)
    clear_oidc_state_cookie(redirect)
    return redirect


@app.post("/auth/logout", response_model=AuthStatus)
def auth_logout(response: Response) -> AuthStatus:
    clear_session_cookie(response)
    clear_oidc_state_cookie(response)
    return AuthStatus(authenticated=False, expiresAt=None)


@app.get("/auth/me", response_model=AuthStatus)
def auth_me(request: Request, settings: Settings = Depends(_settings_dep)) -> AuthStatus:
    ok, expires_at = authenticated(request, settings)
    if not ok:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="unauthorized")
    claims = session_claims(request, settings)
    principal = _principal_context(request, settings, request.app.state.cp_state)
    return AuthStatus(
        authenticated=True,
        expiresAt=expires_at,
        actor=claims.get("actor"),
        displayName=claims.get("display_name"),
        email=claims.get("email"),
        role=(principal.role if principal else None),
        orgId=(principal.org_id if principal else None),
        orgType=(principal.org_type if principal else None),
    )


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
    request: Request,
    search: str | None = None,
    health: str | None = None,
    syncStatus: str | None = None,
    channel: str | None = None,
    region: str | None = None,
    page: int = 1,
    pageSize: int = 10,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> PaginatedInstances:
    principal = _principal_context(request, settings, state)
    items, total = state.get_instances(
        search=search,
        health=health,
        sync_status=syncStatus,
        channel=channel,
        region=region,
        page=page,
        page_size=pageSize,
        principal=principal,
    )
    return PaginatedInstances(items=items, total=total)


@app.get(
    "/instances/{instance_id}",
    dependencies=[Depends(require_admin_key)],
)
def get_instance(
    instance_id: str,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
):
    principal = _principal_context(request, settings, state)
    try:
        return state.get_instance(instance_id, principal=principal)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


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
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> InstancePlacement:
    try:
        placement = state.move_instance(
            instance_id=instance_id,
            target_node_id=payload.targetNodeId,
            reason=payload.reason,
            actor=_request_actor(request, settings),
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
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> ProvisioningJob:
    principal = _principal_context(request, settings, state)
    if not state.authorize_provision(principal):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="provisioning not allowed for current principal",
        )
    try:
        return state.provision_instance(
            slug=payload.slug,
            customer=payload.customer,
            environment=payload.environment,
            region=payload.region,
            channel=payload.channel,
            actor=_request_actor(request, settings),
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
    instance_id: str,
    payload: SyncRequest,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, str]:
    principal = _principal_context(request, settings, state)
    if not state.authorize_instance_capability(instance_id, "manage_instance", principal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="instance access denied")
    try:
        state.trigger_sync(
            instance_id=instance_id,
            reason=payload.reason,
            force=payload.force,
            actor=_request_actor(request, settings),
            idempotency_key=payload.idempotencyKey,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return {"status": "accepted"}


@app.post(
    "/instances/sync",
    dependencies=[Depends(require_admin_key)],
    response_model=EnvironmentSyncResult,
)
def trigger_environment_sync(
    payload: EnvironmentSyncRequest,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> EnvironmentSyncResult:
    try:
        return state.trigger_environment_sync(
            environment=payload.environment,
            reason=payload.reason,
            force=payload.force,
            actor=_request_actor(request, settings),
            include_frozen=payload.includeFrozen,
            include_instance_ids=payload.includeInstanceIds,
            exclude_instance_ids=payload.excludeInstanceIds,
            idempotency_key=payload.idempotencyKey,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.post("/instances/{instance_id}/freeze", dependencies=[Depends(require_admin_key)])
def set_freeze(
    instance_id: str,
    payload: FreezeRequest,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, str]:
    principal = _principal_context(request, settings, state)
    if not state.authorize_instance_capability(instance_id, "manage_instance", principal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="instance access denied")
    try:
        state.set_freeze(
            instance_id=instance_id,
            frozen=payload.frozen,
            reason=payload.reason,
            actor=_request_actor(request, settings),
            idempotency_key=payload.idempotencyKey,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return {"status": "updated"}


@app.delete(
    "/instances/{instance_id}",
    dependencies=[Depends(require_admin_key)],
    response_model=DeleteInstanceResult,
)
def delete_instance(
    instance_id: str,
    payload: DeleteInstancePayload,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> DeleteInstanceResult:
    principal = _principal_context(request, settings, state)
    if not state.authorize_instance_capability(instance_id, "manage_instance", principal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="instance access denied")
    try:
        result = state.delete_instance(
            instance_id=instance_id,
            reason=payload.reason,
            actor=_request_actor(request, settings),
            keep_data=payload.keepData,
            keep_database=payload.keepDatabase,
            keep_dns=payload.keepDns,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return DeleteInstanceResult(**result)


@app.patch(
    "/instances/{instance_id}/metadata",
    dependencies=[Depends(require_admin_key)],
    response_model=InstanceDetail,
)
def update_instance_metadata(
    instance_id: str,
    payload: UpdateInstanceMetadataPayload,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> InstanceDetail:
    principal = _principal_context(request, settings, state)
    if not state.authorize_instance_capability(instance_id, "manage_instance", principal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="instance access denied")
    try:
        return state.update_instance_metadata(
            instance_id=instance_id,
            reason=payload.reason,
            actor=_request_actor(request, settings),
            environment=payload.environment,
            labels=payload.labels,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.post(
    "/instances/{instance_id}/keycloak/enable",
    dependencies=[Depends(require_admin_key)],
    response_model=EnableInstanceKeycloakResult,
)
def enable_instance_keycloak(
    instance_id: str,
    payload: EnableInstanceKeycloakPayload,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> EnableInstanceKeycloakResult:
    principal = _principal_context(request, settings, state)
    if not state.authorize_instance_capability(instance_id, "manage_instance", principal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="instance access denied")
    try:
        return state.enable_instance_keycloak(
            instance_id=instance_id,
            reason=payload.reason,
            actor=_request_actor(request, settings),
            force=payload.force,
            issuer_url=payload.issuerUrl,
            client_id=payload.clientId,
            client_secret=payload.clientSecret,
            scopes=payload.scopes,
            email_claim=payload.emailClaim,
            name_claim=payload.nameClaim,
            groups_claim=payload.groupsClaim,
            allowed_domains=payload.allowedDomains,
            required_groups=payload.requiredGroups,
            role_mappings=payload.roleMappings,
            export_admin_key=payload.exportAdminKey,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.get(
    "/instances/{instance_id}/reports/compliance/scorecard",
    dependencies=[Depends(require_admin_key)],
)
def get_instance_report_scorecard(
    instance_id: str,
    baselinePackId: str = Query(..., min_length=1),
    framework: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    includeExceptions: bool = Query(default=True),
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    principal = _principal_context(request, settings, state)
    try:
        return state.instance_report_scorecard(
            instance_id=instance_id,
            baseline_pack_id=baselinePackId,
            framework=framework,
            severity=severity,
            include_exceptions=includeExceptions,
            principal=principal,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.get(
    "/instances/{instance_id}/reports/compliance/baseline-packs",
    dependencies=[Depends(require_admin_key)],
)
def get_instance_report_baseline_packs(
    instance_id: str,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    principal = _principal_context(request, settings, state)
    try:
        return state.instance_report_baseline_packs(instance_id=instance_id, principal=principal)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.get(
    "/instances/{instance_id}/reports/compliance/device-posture-trend",
    dependencies=[Depends(require_admin_key)],
)
def get_instance_report_device_posture_trend(
    instance_id: str,
    baselinePackId: str = Query(..., min_length=1),
    windowDays: int = Query(default=30, ge=1, le=365),
    framework: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    includeExceptions: bool = Query(default=True),
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    principal = _principal_context(request, settings, state)
    try:
        return state.instance_report_device_posture_trend(
            instance_id=instance_id,
            baseline_pack_id=baselinePackId,
            window_days=windowDays,
            framework=framework,
            severity=severity,
            include_exceptions=includeExceptions,
            principal=principal,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.get(
    "/instances/{instance_id}/reports/compliance/waiver-aging",
    dependencies=[Depends(require_admin_key)],
)
def get_instance_report_waiver_aging(
    instance_id: str,
    baselinePackId: str = Query(..., min_length=1),
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    principal = _principal_context(request, settings, state)
    try:
        return state.instance_report_waiver_aging(
            instance_id=instance_id,
            baseline_pack_id=baselinePackId,
            principal=principal,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.post(
    "/instances/{instance_id}/reports/compliance/exports",
    dependencies=[Depends(require_admin_key)],
)
def create_instance_report_export(
    instance_id: str,
    payload: InstanceComplianceReportExportPayload,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    principal = _principal_context(request, settings, state)
    try:
        return state.instance_report_export_create(
            instance_id=instance_id,
            baseline_pack_id=payload.baselinePackId,
            window_days=payload.windowDays,
            framework=payload.framework,
            severity=payload.severity,
            include_exceptions=payload.includeExceptions,
            principal=principal,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.get(
    "/instances/{instance_id}/reports/compliance/exports",
    dependencies=[Depends(require_admin_key)],
)
def list_instance_report_exports(
    instance_id: str,
    baselinePackId: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    principal = _principal_context(request, settings, state)
    try:
        return state.instance_report_export_list(
            instance_id=instance_id,
            baseline_pack_id=baselinePackId,
            limit=limit,
            offset=offset,
            principal=principal,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.get(
    "/instances/{instance_id}/reports/compliance/exports/{export_id}",
    dependencies=[Depends(require_admin_key)],
)
def get_instance_report_export(
    instance_id: str,
    export_id: str,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    principal = _principal_context(request, settings, state)
    try:
        return state.instance_report_export_status(
            instance_id=instance_id, export_id=export_id, principal=principal
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@app.get(
    "/instances/{instance_id}/reports/compliance/exports/{export_id}/download",
    dependencies=[Depends(require_admin_key)],
)
def download_instance_report_export(
    instance_id: str,
    export_id: str,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> Response:
    principal = _principal_context(request, settings, state)
    try:
        payload = state.instance_report_export_download_bytes(
            instance_id=instance_id,
            export_id=export_id,
            principal=principal,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    headers = {
        "Content-Disposition": f'attachment; filename="instance-compliance-report-{export_id}.zip"'
    }
    return Response(content=payload, media_type="application/zip", headers=headers)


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


@app.post(
    "/nodes/onboarding/tokens",
    dependencies=[Depends(require_admin_key)],
    response_model=NodeOnboardingTokenResponse,
)
def create_node_onboarding_token(
    payload: CreateNodeOnboardingTokenPayload,
    state: ControlPlaneState = Depends(_state_dep),
    settings: Settings = Depends(_settings_dep),
) -> NodeOnboardingTokenResponse:
    token, expires_at = state.create_node_onboarding_token(
        region=payload.region,
        max_instances=payload.maxInstances,
        labels=payload.labels,
        ttl_seconds=payload.ttlSeconds,
    )
    script = _render_node_bootstrap_script(
        control_api_base_url=settings.control_public_api_base_url,
        onboarding_token=token,
        region=payload.region,
        max_instances=payload.maxInstances,
        labels=payload.labels,
        bootstrap_node_name=payload.bootstrapNodeName,
        k3s_url=payload.k3sUrl,
        k3s_token=payload.k3sToken,
        k3s_node_name=payload.k3sNodeName,
    )
    return NodeOnboardingTokenResponse(
        token=token,
        expiresAt=expires_at,
        bootstrapScript=script,
    )


@app.post("/nodes/onboarding/register", response_model=NodeDetail)
def register_node_onboarding(
    payload: RegisterNodeOnboardingPayload, state: ControlPlaneState = Depends(_state_dep)
) -> NodeDetail:
    try:
        return state.register_node_with_onboarding_token(
            token=payload.token,
            name=payload.name,
            address=payload.address,
            labels=payload.labels,
        )
    except ValueError as exc:
        message = str(exc).lower()
        if "expired" in message or "invalid" in message or "used" in message:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.get(
    "/nodes/onboarding/tokens",
    dependencies=[Depends(require_admin_key)],
    response_model=list[NodeOnboardingTokenSummary],
)
def get_node_onboarding_tokens(
    state: ControlPlaneState = Depends(_state_dep),
) -> list[NodeOnboardingTokenSummary]:
    return state.list_node_onboarding_tokens()


@app.post(
    "/nodes/onboarding/tokens/{token_id}/revoke",
    dependencies=[Depends(require_admin_key)],
    response_model=NodeOnboardingTokenSummary,
)
def revoke_node_onboarding_token(
    token_id: str, state: ControlPlaneState = Depends(_state_dep)
) -> NodeOnboardingTokenSummary:
    try:
        return state.revoke_node_onboarding_token(token_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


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
    "/library/{item_type}/{item_id}/impact",
    dependencies=[Depends(require_admin_key)],
    response_model=LibraryImpactSummary,
)
def get_library_impact(
    item_type: str, item_id: str, state: ControlPlaneState = Depends(_state_dep)
) -> LibraryImpactSummary:
    return state.library_impact(item_type=item_type, item_id=item_id)


@app.post(
    "/library/script/validate",
    dependencies=[Depends(require_admin_key)],
    response_model=ScriptValidationResult,
)
def validate_script(
    payload: ScriptValidationPayload, state: ControlPlaneState = Depends(_state_dep)
) -> ScriptValidationResult:
    return state.validate_script_content(payload.content)


@app.post(
    "/library/{item_type}", dependencies=[Depends(require_admin_key)], response_model=LibraryItem
)
def create_library_item(
    item_type: str,
    payload: CreateLibraryItemPayload,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> LibraryItem:
    try:
        return state.create_library_item(
            item_type=item_type,
            name=payload.name,
            support_tier=payload.supportTier,
            description=payload.description,
            deprecated=payload.deprecated,
            tags=payload.tags,
            version=payload.version,
            status=payload.status,
            sha256_value=payload.sha256,
            notes=payload.notes,
            content=payload.content,
            language=payload.language,
            source_type=payload.sourceType,
            winget_id=payload.wingetId,
            winget_source=payload.wingetSource,
            winget_version=payload.wingetVersion,
            pre_install_script_id=payload.preInstallScriptId,
            post_install_script_id=payload.postInstallScriptId,
            uninstall_script_id=payload.uninstallScriptId,
            detect_script=payload.detectScript,
            install_script=payload.installScript,
            uninstall_script=payload.uninstallScript,
            install_timeout_seconds=payload.installTimeoutSeconds,
            allow_upgrade=payload.allowUpgrade,
            definition_json=payload.definitionJson,
            actor=_request_actor(request, settings),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.patch(
    "/library/{item_type}/{item_id}",
    dependencies=[Depends(require_admin_key)],
    response_model=LibraryItem,
)
def update_library_item(
    item_type: str,
    item_id: str,
    payload: UpdateLibraryItemPayload,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> LibraryItem:
    try:
        return state.update_library_item(
            item_type=item_type,
            item_id=item_id,
            name=payload.name,
            support_tier=payload.supportTier,
            description=payload.description,
            deprecated=payload.deprecated,
            tags=payload.tags,
            actor=_request_actor(request, settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.post(
    "/library/{item_type}/{item_id}/versions",
    dependencies=[Depends(require_admin_key)],
    response_model=LibraryItem,
)
def create_library_version(
    item_type: str,
    item_id: str,
    payload: CreateLibraryVersionPayload,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> LibraryItem:
    try:
        return state.create_library_version(
            item_type=item_type,
            item_id=item_id,
            version=payload.version,
            status=payload.status,
            sha256_value=payload.sha256,
            notes=payload.notes,
            content=payload.content,
            language=payload.language,
            source_type=payload.sourceType,
            winget_id=payload.wingetId,
            winget_source=payload.wingetSource,
            winget_version=payload.wingetVersion,
            pre_install_script_id=payload.preInstallScriptId,
            post_install_script_id=payload.postInstallScriptId,
            uninstall_script_id=payload.uninstallScriptId,
            detect_script=payload.detectScript,
            install_script=payload.installScript,
            uninstall_script=payload.uninstallScript,
            install_timeout_seconds=payload.installTimeoutSeconds,
            allow_upgrade=payload.allowUpgrade,
            definition_json=payload.definitionJson,
            actor=_request_actor(request, settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.post(
    "/library/{item_type}/{item_id}/set-latest",
    dependencies=[Depends(require_admin_key)],
    response_model=LibraryItem,
)
def set_library_latest(
    item_type: str,
    item_id: str,
    payload: SetLibraryLatestPayload,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> LibraryItem:
    try:
        return state.set_library_latest(
            item_type=item_type,
            item_id=item_id,
            version=payload.version,
            actor=_request_actor(request, settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.delete("/library/{item_type}/{item_id}", dependencies=[Depends(require_admin_key)])
def delete_library_item(
    item_type: str,
    item_id: str,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, str]:
    try:
        state.delete_library_item(
            item_type=item_type,
            item_id=item_id,
            actor=_request_actor(request, settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"status": "deleted"}


def get_software_validation_queue(
    status: str | None = None,
    search: str | None = None,
    state: ControlPlaneState = Depends(_state_dep),
) -> list[SoftwareValidationQueueItem]:
    return state.software_validation_queue(status_filter=status, search=search)


@app.get(
    "/library/software/{item_id}/versions/{version}/validation",
    dependencies=[Depends(require_admin_key)],
    response_model=SoftwareValidationRecord,
)
def get_software_validation(
    item_id: str,
    version: str,
    state: ControlPlaneState = Depends(_state_dep),
) -> SoftwareValidationRecord:
    try:
        return state.get_software_validation(item_id=item_id, version=version)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.put(
    "/library/software/{item_id}/versions/{version}/validation",
    dependencies=[Depends(require_admin_key)],
    response_model=SoftwareValidationRecord,
)
def put_software_validation(
    item_id: str,
    version: str,
    payload: UpdateSoftwareValidationPayload,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> SoftwareValidationRecord:
    try:
        return state.update_software_validation(
            item_id=item_id,
            version=version,
            status=payload.status,
            validation_profile=payload.validationProfile,
            decision_summary=payload.decisionSummary,
            reason=payload.reason,
            correlation_id=payload.correlationId,
            actor=_request_actor(request, settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.post(
    "/library/software/{item_id}/versions/{version}/validation/evidence",
    dependencies=[Depends(require_admin_key)],
    response_model=SoftwareValidationRecord,
)
def post_software_validation_evidence(
    item_id: str,
    version: str,
    payload: AddSoftwareValidationEvidencePayload,
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> SoftwareValidationRecord:
    try:
        return state.add_software_validation_evidence(
            item_id=item_id,
            version=version,
            signal_key=payload.signalKey,
            signal_value=payload.signalValue,
            signal_level=payload.signalLevel,
            source=payload.source,
            collected_at=payload.collectedAt,
            actor=_request_actor(request, settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get(
    "/library/software/{item_id}/versions/{version}/validation/history",
    dependencies=[Depends(require_admin_key)],
    response_model=list[SoftwareValidationHistory],
)
def get_software_validation_history(
    item_id: str,
    version: str,
    state: ControlPlaneState = Depends(_state_dep),
) -> list[SoftwareValidationHistory]:
    try:
        return state.software_validation_history(item_id=item_id, version=version)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get(
    "/feed/revisions", dependencies=[Depends(require_admin_key)], response_model=list[FeedRevision]
)
def get_revisions(
    channel: str | None = None, state: ControlPlaneState = Depends(_state_dep)
) -> list[FeedRevision]:
    return state.revisions(channel)


@app.get(
    "/feed/revisions/{revision}/preflight",
    dependencies=[Depends(require_admin_key)],
    response_model=PublishRevisionPreflight,
)
def publish_revision_preflight(
    revision: str, state: ControlPlaneState = Depends(_state_dep)
) -> PublishRevisionPreflight:
    try:
        return state.revision_publish_preflight(revision)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get(
    "/feed/revisions/{channel}/{revision}",
    dependencies=[Depends(require_admin_key)],
    response_model=FeedRevisionDetail,
)
def get_revision_detail(
    channel: FeedChannel, revision: str, state: ControlPlaneState = Depends(_state_dep)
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
    revision: str,
    request: Request,
    payload: PublishRevisionPayload | None = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> PublishRevisionPreflight:
    try:
        return state.publish_revision(
            revision,
            actor=_request_actor(request, settings),
            force=bool(payload and payload.force),
            reason=(payload.reason if payload else None),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@app.get(
    "/feed/revisions/{revision}/verify",
    dependencies=[Depends(require_admin_key)],
    response_model=FeedRevisionVerifyResult,
)
def verify_revision(
    revision: str, state: ControlPlaneState = Depends(_state_dep)
) -> FeedRevisionVerifyResult:
    try:
        return state.verify_revision_publisher(revision)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get(
    "/feed/releases/{revision}/status",
    dependencies=[Depends(require_admin_key)],
    response_model=FeedReleaseStatus,
)
def get_release_status(
    revision: str,
    environment: str = "prod",
    includeFrozen: bool = False,
    state: ControlPlaneState = Depends(_state_dep),
) -> FeedReleaseStatus:
    try:
        normalized_environment = "dev" if environment == "dev" else "prod"
        return state.feed_release_status(
            revision,
            environment=normalized_environment,  # type: ignore[arg-type]
            include_frozen=includeFrozen,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.post(
    "/feed/revisions/{revision}/release",
    dependencies=[Depends(require_admin_key)],
    response_model=FeedReleaseStatus,
)
def release_revision(
    revision: str,
    request: Request,
    payload: ReleaseRevisionPayload | None = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> FeedReleaseStatus:
    try:
        return state.release_revision(
            revision,
            actor=_request_actor(request, settings),
            force=bool(payload and payload.force),
            reason=(payload.reason if payload else None),
            environment=((payload.environment if payload else "prod") or "prod"),
            include_frozen=bool(payload and payload.includeFrozen),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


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


@app.get("/orgs/{org_id}/entitlements", dependencies=[Depends(require_admin_key)])
def get_org_entitlements(
    org_id: str,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    principal = _principal_context(request, settings, state)
    _require_provider_superadmin(principal)
    try:
        return state.org_entitlements(org_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.patch("/orgs/{org_id}/entitlements", dependencies=[Depends(require_admin_key)])
def patch_org_entitlements(
    org_id: str,
    payload: EntitlementsPayload,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    principal = _principal_context(request, settings, state)
    _require_provider_superadmin(principal)
    try:
        return state.update_org_entitlements(
            org_id=org_id,
            max_instances=payload.maxInstances,
            max_managed_customers=payload.maxManagedCustomers,
            allow_instance_provisioning=payload.allowInstanceProvisioning,
            allow_compliance_reporting=payload.allowComplianceReporting,
            allow_shared_instance_mode=payload.allowSharedInstanceMode,
            allow_advanced_support_controls=payload.allowAdvancedSupportControls,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get("/support-grants", dependencies=[Depends(require_admin_key)])
def get_support_grants(
    instanceId: str | None = Query(default=None),
    status: str | None = Query(default=None),
    request: Request = None,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> list[dict[str, object]]:
    principal = _principal_context(request, settings, state)
    return state.list_support_grants(instance_id=instanceId, status=status, principal=principal)


@app.post("/support-grants", dependencies=[Depends(require_admin_key)])
def create_support_grant(
    payload: SupportGrantCreatePayload,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    actor = _request_actor(request, settings)
    try:
        return state.create_support_grant(
            instance_id=payload.instanceId,
            requested_by=actor,
            capabilities=payload.capabilities,
            starts_at=payload.startsAt,
            expires_at=payload.expiresAt,
            reason=payload.reason,
            ticket_ref=payload.ticketRef,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.post("/support-grants/{grant_id}/approve", dependencies=[Depends(require_admin_key)])
def approve_support_grant(
    grant_id: str,
    payload: SupportGrantDecisionPayload,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    actor = _request_actor(request, settings)
    principal = _principal_context(request, settings, state)
    try:
        current = state.get_support_grant(grant_id)
        if principal is not None:
            if principal.org_type != "customer" or principal.org_id != str(
                current.get("customerOrgId") or ""
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="customer ownership required to approve support grant",
                )
        return state.approve_support_grant(grant_id=grant_id, approved_by=actor)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.post("/support-grants/{grant_id}/revoke", dependencies=[Depends(require_admin_key)])
def revoke_support_grant(
    grant_id: str,
    payload: SupportGrantDecisionPayload,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, object]:
    actor = _request_actor(request, settings)
    principal = _principal_context(request, settings, state)
    try:
        current = state.get_support_grant(grant_id)
        if principal is not None:
            if principal.org_type != "customer" or principal.org_id != str(
                current.get("customerOrgId") or ""
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="customer ownership required to revoke support grant",
                )
        return state.revoke_support_grant(grant_id=grant_id, approved_by=actor)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get(
    "/integrations/providers",
    dependencies=[Depends(require_admin_key)],
    response_model=list[IntegrationProvider],
)
def list_integration_providers(
    state: ControlPlaneState = Depends(_state_dep),
) -> list[IntegrationProvider]:
    return state.list_integration_providers()


@app.get(
    "/integrations/connections",
    dependencies=[Depends(require_admin_key)],
    response_model=list[IntegrationConnection],
)
def list_integration_connections(
    request: Request,
    instanceId: str | None = Query(default=None),
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> list[IntegrationConnection]:
    principal = _principal_context(request, settings, state)
    return state.list_integration_connections(principal=principal, instance_id=instanceId)


@app.post(
    "/integrations/connections",
    dependencies=[Depends(require_admin_key)],
    response_model=IntegrationConnection,
)
def create_integration_connection(
    payload: CreateIntegrationConnectionPayload,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> IntegrationConnection:
    principal = _principal_context(request, settings, state)
    try:
        return state.create_integration_connection(
            instance_id=payload.instanceId,
            provider=payload.provider,
            display_name=payload.displayName,
            config=payload.config,
            actor=_request_actor(request, settings),
            principal=principal,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.post(
    "/integrations/connections/{connection_id}/connect",
    dependencies=[Depends(require_admin_key)],
    response_model=ConnectIntegrationResult,
)
def connect_integration_connection(
    connection_id: str,
    payload: ConnectIntegrationPayload,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> ConnectIntegrationResult:
    principal = _principal_context(request, settings, state)
    try:
        return state.connect_integration(
            connection_id=connection_id,
            actor=_request_actor(request, settings),
            principal=principal,
            oauth_tenant_id=payload.oauthTenantId,
            oauth_client_id=payload.oauthClientId,
            oauth_client_secret=payload.oauthClientSecret,
            oauth_scopes=payload.oauthScopes,
            api_base_url=payload.apiBaseUrl,
            api_token=payload.apiToken,
            public_api_base_url=settings.control_public_api_base_url,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get("/integrations/oauth/microsoft365/callback")
def integration_microsoft_oauth_callback(
    state: str,
    code: str | None = None,
    error: str | None = None,
    cp_state: ControlPlaneState = Depends(_state_dep),
    settings: Settings = Depends(_settings_dep),
) -> RedirectResponse:
    try:
        cp_state.complete_microsoft_oauth_callback(
            state_token=state,
            code=code,
            error=error,
            public_api_base_url=settings.control_public_api_base_url,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return RedirectResponse(url="/integrations?oauth=success", status_code=status.HTTP_302_FOUND)


@app.post(
    "/integrations/connections/{connection_id}/disconnect",
    dependencies=[Depends(require_admin_key)],
    response_model=IntegrationConnection,
)
def disconnect_integration_connection(
    connection_id: str,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> IntegrationConnection:
    principal = _principal_context(request, settings, state)
    try:
        return state.disconnect_integration(
            connection_id=connection_id,
            actor=_request_actor(request, settings),
            principal=principal,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get(
    "/integrations/connections/{connection_id}/health",
    dependencies=[Depends(require_admin_key)],
    response_model=IntegrationConnectionHealth,
)
def get_integration_connection_health(
    connection_id: str,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> IntegrationConnectionHealth:
    principal = _principal_context(request, settings, state)
    try:
        return state.integration_connection_health(connection_id=connection_id, principal=principal)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.post(
    "/integrations/connections/{connection_id}/sync",
    dependencies=[Depends(require_admin_key)],
    response_model=IntegrationSyncRun,
)
def trigger_integration_sync(
    connection_id: str,
    payload: TriggerIntegrationSyncPayload,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> IntegrationSyncRun:
    principal = _principal_context(request, settings, state)
    try:
        return state.trigger_integration_sync(
            connection_id=connection_id,
            sync_type=payload.syncType,
            trigger=payload.trigger,
            actor=_request_actor(request, settings),
            principal=principal,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get(
    "/integrations/sync-runs",
    dependencies=[Depends(require_admin_key)],
    response_model=list[IntegrationSyncRun],
)
def list_integration_sync_runs(
    request: Request,
    instanceId: str | None = Query(default=None),
    connectionId: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> list[IntegrationSyncRun]:
    principal = _principal_context(request, settings, state)
    return state.list_integration_sync_runs(
        principal=principal,
        instance_id=instanceId,
        connection_id=connectionId,
        limit=limit,
    )


@app.post(
    "/integrations/syncro/tickets",
    dependencies=[Depends(require_admin_key)],
)
def create_syncro_ticket(
    payload: CreateIntegrationTicketPayload,
    request: Request,
    settings: Settings = Depends(_settings_dep),
    state: ControlPlaneState = Depends(_state_dep),
) -> dict[str, str]:
    principal = _principal_context(request, settings, state)
    try:
        return state.create_syncro_ticket(
            instance_id=payload.instanceId,
            title=payload.title,
            description=payload.description,
            severity=payload.severity,
            finding_id=payload.findingId,
            device_name=payload.deviceName,
            actor=_request_actor(request, settings),
            principal=principal,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.get("/settings", dependencies=[Depends(require_admin_key)], response_model=SettingsInfo)
def get_settings(
    settings: Settings = Depends(_settings_dep), state: ControlPlaneState = Depends(_state_dep)
) -> SettingsInfo:
    return state.settings(
        app_name=settings.app_name,
        environment=settings.environment,
        region=settings.region,
        version=__version__,
        oidc_enabled=settings.control_oidc_enabled,
        oidc_issuer=settings.control_oidc_issuer,
        oidc_client_id=settings.control_oidc_client_id,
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
