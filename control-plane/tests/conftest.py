from __future__ import annotations

import base64
from pathlib import Path

import pytest
from baseliner_control_plane.config import Settings
from baseliner_control_plane.data import ControlPlaneState
from baseliner_control_plane.db import ControlPlaneDatabase
from baseliner_control_plane.main import create_app
from baseliner_control_plane.provisioning import ProvisioningExecutor
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def _test_feed_private_key() -> str:
    private_key = Ed25519PrivateKey.generate()
    raw_key = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return base64.b64encode(raw_key).decode("utf-8")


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
        placement_policy="binpack",
        placement_headroom_slots=0,
        node_stale_heartbeat_seconds=300,
        seed_fixtures=True,
        provision_async_enabled=False,
        provision_running_timeout_seconds=1800,
        provision_reaper_interval_seconds=10,
        provision_retry_max_attempts=3,
        provision_retry_backoff_seconds=2,
        bootstrap_node_auto_register=False,
        bootstrap_node_name="k3s-localhost",
        bootstrap_node_address="127.0.0.1",
        bootstrap_node_region="us-east-1",
        bootstrap_node_max_instances=200,
        control_session_secret="test-session-secret",
        control_session_ttl_seconds=3600,
        control_session_cookie_secure=False,
        control_oidc_enabled=False,
        control_oidc_issuer="https://keycloak.example/realms/baseliner-control",
        control_oidc_discovery_url="https://keycloak.example/realms/baseliner-control/.well-known/openid-configuration",
        control_oidc_client_id="control-ui",
        control_oidc_client_secret="",
        control_oidc_redirect_uri="https://baseliner.online/api/auth/callback",
        control_oidc_scopes=("openid", "profile", "email"),
        control_oidc_timeout_seconds=5,
        control_public_api_base_url="https://baseliner.online/api",
        control_action_mode="state",
        control_tenant_admin_key="",
        control_tenant_api_timeout_seconds=10,
        control_tenant_api_verify_tls=False,
        control_tenant_api_origin="",
        control_integrations_stub_mode=True,
        control_feed_public_base_url="https://feed.baseliner.online/feed/v1",
        control_feed_local_export_dir=str(tmp_path / "feed-export"),
        control_feed_private_key=_test_feed_private_key(),
        control_feed_gcs_bucket="",
        control_feed_gcs_prefix="",
        control_feed_gcs_project="",
        control_feed_gcs_impersonate_service_account="",
    )
    app.state.cp_db = ControlPlaneDatabase(db_url)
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
    return app


@pytest.fixture
def cp_state(cp_app) -> ControlPlaneState:
    return cp_app.state.cp_state


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"X-Control-Admin-Key": "change-me-control"}
