from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from baseliner_control_plane.data import AccessPrincipal, ControlPlaneState


def _provider_principal(cp_state: ControlPlaneState) -> AccessPrincipal:
    return cp_state.resolve_access_principal(
        actor="avery@baseliner.online",
        email="avery@baseliner.online",
        via_admin_key=True,
    )


def test_integration_connection_lifecycle(cp_state: ControlPlaneState) -> None:
    principal = _provider_principal(cp_state)

    created = cp_state.create_integration_connection(
        instance_id="inst-003",
        provider="syncro",
        display_name="Syncro Primary",
        config={"apiBaseUrl": "https://syncro.example"},
        actor=principal.actor,
        principal=principal,
    )
    assert created.provider == "syncro"
    assert created.status == "disconnected"

    connected = cp_state.connect_integration(
        connection_id=created.id,
        actor=principal.actor,
        principal=principal,
        api_base_url="https://syncro.example",
        api_token="syncro-token-value",
        public_api_base_url="https://baseliner.online/api",
    )
    assert connected.connection.status == "connected"

    sync = cp_state.trigger_integration_sync(
        connection_id=created.id,
        sync_type="assets",
        trigger="manual",
        actor=principal.actor,
        principal=principal,
    )
    assert sync.status == "succeeded"
    assert sync.stats.get("fetched", 0) >= 0

    runs = cp_state.list_integration_sync_runs(
        principal=principal, instance_id="inst-003", limit=10
    )
    assert any(item.id == sync.id for item in runs)

    health = cp_state.integration_connection_health(connection_id=created.id, principal=principal)
    assert health.status in {"connected", "error"}

    disconnected = cp_state.disconnect_integration(
        connection_id=created.id,
        actor=principal.actor,
        principal=principal,
    )
    assert disconnected.status == "disconnected"


def test_microsoft_oauth_stub_flow(cp_state: ControlPlaneState) -> None:
    principal = _provider_principal(cp_state)

    created = cp_state.create_integration_connection(
        instance_id="inst-003",
        provider="microsoft365",
        display_name="M365 Tenant",
        config={},
        actor=principal.actor,
        principal=principal,
    )

    connect_result = cp_state.connect_integration(
        connection_id=created.id,
        actor=principal.actor,
        principal=principal,
        oauth_tenant_id="tenant-123",
        oauth_client_id="client-123",
        oauth_client_secret="secret-123",
        oauth_scopes=["openid", "profile", "offline_access"],
        public_api_base_url="https://baseliner.online/api",
    )
    assert connect_result.status == "authorization_required"
    assert connect_result.authorizationUrl

    state_token = parse_qs(urlparse(connect_result.authorizationUrl).query)["state"][0]
    completed = cp_state.complete_microsoft_oauth_callback(
        state_token=state_token,
        code="fake-code",
        error=None,
        public_api_base_url="https://baseliner.online/api",
    )
    assert completed.status == "connected"

    sync = cp_state.trigger_integration_sync(
        connection_id=created.id,
        sync_type="vulns",
        trigger="manual",
        actor=principal.actor,
        principal=principal,
    )
    assert sync.status == "succeeded"


def test_syncro_ticket_requires_connection(cp_state: ControlPlaneState) -> None:
    principal = _provider_principal(cp_state)

    try:
        cp_state.create_syncro_ticket(
            instance_id="inst-003",
            title="Open finding",
            description="Create ticket from finding",
            severity="high",
            finding_id="finding-1",
            device_name="DESKTOP-FTVVO4A",
            actor=principal.actor,
            principal=principal,
        )
        raise AssertionError("expected missing integration to fail")
    except LookupError:
        pass
