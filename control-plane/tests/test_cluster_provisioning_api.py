from __future__ import annotations

from datetime import UTC, datetime, timedelta
from time import sleep, time
from typing import cast

import pytest
from baseliner_control_plane.data import ControlPlaneState
from baseliner_control_plane.db import CPInstance, CPInstanceDatabase, CPNode, CPProvisioningJob
from baseliner_control_plane.main import (
    activate_node,
    cancel_provisioning_job,
    dashboard_database,
    database_instances,
    decommission_node,
    delete_instance,
    drain_node,
    enable_instance_keycloak,
    get_instance_placement,
    get_instance_provisioning_job,
    get_node,
    get_nodes,
    get_provisioning_job,
    get_provisioning_job_steps,
    get_provisioning_jobs,
    get_provisioning_reaper_status,
    heartbeat_node,
    move_instance,
    provision_instance,
    provision_preflight,
    register_node,
    retry_provisioning_job,
    trigger_environment_sync,
    update_instance_metadata,
)
from baseliner_control_plane.models import (
    DeleteInstancePayload,
    EnableInstanceKeycloakPayload,
    EnvironmentSyncRequest,
    MoveInstancePayload,
    NodeActionPayload,
    NodeHeartbeatPayload,
    ProvisionInstancePayload,
    ProvisionPreflightPayload,
    RegisterNodePayload,
    UpdateInstanceMetadataPayload,
)
from baseliner_control_plane.provisioning import ProvisioningExecutor
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select


class _DestroyOkExecutor:
    def destroy(
        self,
        slug: str,
        base_url: str,
        keep_data: bool,
        keep_database: bool = False,
        keep_dns: bool = False,
    ):
        return type(
            "DestroyResult",
            (),
            {
                "ok": True,
                "command": ["mock-destroy", "--slug", slug],
                "output": "destroyed",
                "error": None,
                "steps": [
                    {
                        "name": "delete",
                        "status": "ok",
                        "message": f"destroyed {slug}",
                        "timestamp": datetime.now(tz=UTC)
                        .replace(microsecond=0)
                        .isoformat()
                        .replace("+00:00", "Z"),
                    }
                ],
            },
        )()


class _DestroyFailExecutor:
    def destroy(
        self,
        slug: str,
        base_url: str,
        keep_data: bool,
        keep_database: bool = False,
        keep_dns: bool = False,
    ):
        return type(
            "DestroyResult",
            (),
            {
                "ok": False,
                "command": ["mock-destroy", "--slug", slug],
                "output": "",
                "error": "destroy failed",
                "steps": [],
            },
        )()


class _DestroyCaptureExecutor:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def destroy(
        self,
        slug: str,
        base_url: str,
        keep_data: bool,
        keep_database: bool = False,
        keep_dns: bool = False,
    ):
        self.calls.append(
            {
                "slug": slug,
                "base_url": base_url,
                "keep_data": keep_data,
                "keep_database": keep_database,
                "keep_dns": keep_dns,
            }
        )
        return type(
            "DestroyResult",
            (),
            {
                "ok": True,
                "command": ["mock-destroy", "--slug", slug],
                "output": "destroyed",
                "error": None,
                "steps": [],
            },
        )()


class _CaptureProvisionExecutor:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def provision(
        self,
        slug: str,
        base_url: str,
        dry_run: bool,
        channel: str,
        environment: str | None = None,
        profile: str = "standard",
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
    ):
        self.calls.append(
            {
                "slug": slug,
                "base_url": base_url,
                "dry_run": dry_run,
                "channel": channel,
                "environment": environment,
                "profile": profile,
                "api_image_override": api_image_override,
                "ui_image_override": ui_image_override,
            }
        )
        return type(
            "ProvisionResult",
            (),
            {
                "ok": True,
                "command": ["mock-provision", "--slug", slug],
                "output": "provisioned",
                "error": None,
                "steps": [
                    {
                        "name": "prepare",
                        "status": "ok",
                        "message": "captured",
                        "timestamp": datetime.now(tz=UTC)
                        .replace(microsecond=0)
                        .isoformat()
                        .replace("+00:00", "Z"),
                    }
                ],
            },
        )()


class _SlowCaptureProvisionExecutor(_CaptureProvisionExecutor):
    def provision(
        self,
        slug: str,
        base_url: str,
        dry_run: bool,
        channel: str,
        environment: str | None = None,
        profile: str = "standard",
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
    ):
        sleep(0.2)
        return super().provision(
            slug=slug,
            base_url=base_url,
            dry_run=dry_run,
            channel=channel,
            environment=environment,
            profile=profile,
            api_image_override=api_image_override,
            ui_image_override=ui_image_override,
        )


class _CancelableProvisionExecutor:
    def __init__(self) -> None:
        self.destroy_calls: list[dict[str, object]] = []

    def provision(
        self,
        slug: str,
        base_url: str,
        dry_run: bool,
        channel: str,
        environment: str | None = None,
        profile: str = "standard",
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
    ):
        sleep(1.0)
        return type(
            "ProvisionResult",
            (),
            {
                "ok": True,
                "command": ["mock-provision", "--slug", slug],
                "output": "provisioned",
                "error": None,
                "steps": [
                    {
                        "name": "prepare",
                        "status": "ok",
                        "message": "captured",
                        "timestamp": datetime.now(tz=UTC)
                        .replace(microsecond=0)
                        .isoformat()
                        .replace("+00:00", "Z"),
                    }
                ],
                "database": None,
            },
        )()

    def destroy(
        self,
        slug: str,
        base_url: str,
        keep_data: bool,
        keep_database: bool = False,
        keep_dns: bool = False,
    ):
        self.destroy_calls.append(
            {
                "slug": slug,
                "base_url": base_url,
                "keep_data": keep_data,
                "keep_database": keep_database,
                "keep_dns": keep_dns,
            }
        )
        return type(
            "DestroyResult",
            (),
            {
                "ok": True,
                "command": ["mock-destroy", "--slug", slug],
                "output": "destroyed",
                "error": None,
                "steps": [
                    {
                        "name": "cleanup",
                        "status": "ok",
                        "message": "cleanup done",
                        "timestamp": datetime.now(tz=UTC)
                        .replace(microsecond=0)
                        .isoformat()
                        .replace("+00:00", "Z"),
                    }
                ],
            },
        )()


def test_nodes_register_and_lifecycle(cp_state: ControlPlaneState) -> None:
    baseline = get_nodes(state=cp_state)
    assert len(baseline) >= 1

    node = register_node(
        payload=RegisterNodePayload(
            name="node-west-2",
            address="10.10.20.2",
            region="us-west",
            maxInstances=4,
            labels={"provider": "local"},
        ),
        state=cp_state,
    )
    assert node.status == "active"

    drain_node(node_id=node.id, payload=NodeActionPayload(reason="maintenance"), state=cp_state)
    fetched = get_node(node_id=node.id, state=cp_state)
    assert fetched.status == "draining"

    activate_node(node_id=node.id, payload=NodeActionPayload(reason="back online"), state=cp_state)
    fetched = get_node(node_id=node.id, state=cp_state)
    assert fetched.status == "active"

    decommission_node(node_id=node.id, payload=NodeActionPayload(reason="retired"), state=cp_state)
    fetched = get_node(node_id=node.id, state=cp_state)
    assert fetched.status == "decommissioned"


def test_provision_move_and_placement(cp_state: ControlPlaneState, cp_app) -> None:
    node = register_node(
        payload=RegisterNodePayload(
            name="node-east-2",
            address="10.0.2.8",
            region="us-east",
            maxInstances=20,
            labels={"provider": "local"},
        ),
        state=cp_state,
    )

    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="acme-test",
            customer="Acme Test",
            environment="prod",
            region="us-east",
            channel="stable",
            preferredNodeId=node.id,
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.status == "succeeded"
    assert job.instanceId

    placement = get_instance_placement(instance_id=job.instanceId, state=cp_state)
    assert placement.nodeId == node.id

    moved = move_instance(
        instance_id=job.instanceId,
        payload=MoveInstancePayload(targetNodeId="node-001", reason="rebalance"),
        state=cp_state,
    )
    assert moved.nodeId == "node-001"


def test_retry_failed_provisioning_job(cp_state: ControlPlaneState, cp_app) -> None:
    class _FailProvisionExecutor:
        def provision(
            self,
            slug: str,
            base_url: str,
            dry_run: bool,
            channel: str,
            environment: str | None = None,
            profile: str = "standard",
            api_image_override: str | None = None,
            ui_image_override: str | None = None,
        ):
            return type(
                "ProvisionResult",
                (),
                {
                    "ok": False,
                    "command": ["mock-provision", "--slug", slug],
                    "output": "",
                    "error": "forced failure",
                    "steps": [
                        {
                            "name": "execute_provision",
                            "status": "error",
                            "message": "forced failure",
                            "timestamp": datetime.now(tz=UTC)
                            .replace(microsecond=0)
                            .isoformat()
                            .replace("+00:00", "Z"),
                        }
                    ],
                    "database": None,
                },
            )()

    cp_state.provisioning = cast(ProvisioningExecutor, _FailProvisionExecutor())

    failed_job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="retry-me",
            customer="Retry Me",
            environment="prod",
            region="us-east",
            channel="stable",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert failed_job.status == "failed"

    cp_state.provisioning = cast(ProvisioningExecutor, _CaptureProvisionExecutor())

    retried = retry_provisioning_job(job_id=failed_job.id, state=cp_state)
    assert retried.status == "succeeded"

    paged = get_provisioning_jobs(page=1, pageSize=25, state=cp_state)
    assert paged.total >= 2
    detail = get_provisioning_job(job_id=retried.id, state=cp_state)
    assert detail.id == retried.id
    steps = get_provisioning_job_steps(job_id=retried.id, state=cp_state)
    assert len(steps) >= 1


def test_enable_instance_keycloak_dev_only(
    cp_state: ControlPlaneState, cp_app, monkeypatch
) -> None:
    captured: list[tuple[str, str]] = []

    def _fake_tenant_admin_request(
        *,
        base_url: str,
        path: str,
        method: str,
        admin_key: str,
        body=None,
        host_header: str | None = None,
    ):
        captured.append((method, path))
        assert base_url.startswith("https://api-")
        assert admin_key == "tenant-admin-key"
        assert host_header is None
        if method == "GET" and path == "/v1/admin/tenants":
            return {"items": [{"id": "00000000-0000-0000-0000-000000000001"}]}
        if method == "PUT" and path.startswith("/v1/admin/tenants/"):
            assert isinstance(body, dict)
            assert body.get("enabled") is True
            assert body.get("client_id") == "control-ui"
            return {"settings": {"enabled": True}}
        raise AssertionError(f"unexpected request {method} {path}")

    monkeypatch.setenv("CONTROL_K8S_BASELINER_ADMIN_KEY", "tenant-admin-key")
    monkeypatch.setattr(cp_state, "_tenant_admin_request", _fake_tenant_admin_request)

    dev_job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="oidc-dev",
            customer="OIDC Dev",
            environment="dev",
            region="us-east",
            channel="stable",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert dev_job.instanceId is not None

    result = enable_instance_keycloak(
        instance_id=dev_job.instanceId,
        payload=EnableInstanceKeycloakPayload(reason="enable sso"),
        state=cp_state,
    )
    assert result.oidcEnabled is True
    assert result.tenantId == "00000000-0000-0000-0000-000000000001"
    assert captured[0] == ("GET", "/v1/admin/tenants")
    assert captured[1][0] == "PUT"

    detail = cp_state.get_instance(dev_job.instanceId)
    assert detail.labels.get("auth.sso") == "keycloak"


def test_enable_instance_keycloak_rejects_prod_without_force(cp_state: ControlPlaneState) -> None:
    with pytest.raises(HTTPException) as exc:
        enable_instance_keycloak(
            instance_id="inst-001",
            payload=EnableInstanceKeycloakPayload(reason="prod should fail"),
            state=cp_state,
        )
    assert exc.value.status_code == 400


def test_get_instance_provisioning_job(cp_state: ControlPlaneState, cp_app) -> None:
    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="prov-link",
            customer="Provision Link",
            environment="prod",
            region="us-east",
            channel="stable",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.status == "succeeded"
    assert job.instanceId is not None

    linked = get_instance_provisioning_job(instance_id=job.instanceId, state=cp_state)
    assert linked is not None
    assert linked.id == job.id


def test_move_hook_drains_source(cp_state: ControlPlaneState, cp_app, monkeypatch) -> None:
    monkeypatch.setenv("CONTROL_MOVE_HOOK", "drain-source")

    node = register_node(
        payload=RegisterNodePayload(
            name="node-hook-target",
            address="10.30.0.10",
            region="us-east",
            maxInstances=10,
            labels={"provider": "local"},
        ),
        state=cp_state,
    )

    # Seed placement on source node.
    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="hook-test",
            customer="Hook Test",
            environment="prod",
            region="us-east",
            channel="stable",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.instanceId

    moved = move_instance(
        instance_id=job.instanceId,
        payload=MoveInstancePayload(targetNodeId=node.id, reason="test hook"),
        state=cp_state,
    )
    assert moved.nodeId == node.id
    source_node = get_node(node_id="node-001", state=cp_state)
    assert source_node.status == "draining"


def test_placement_policy_binpack_vs_spread(cp_state: ControlPlaneState, cp_app) -> None:
    drain_node(
        node_id="node-001",
        payload=NodeActionPayload(reason="isolate placement policy test"),
        state=cp_state,
    )
    node_a = register_node(
        payload=RegisterNodePayload(
            name="node-policy-a",
            address="10.40.0.10",
            region="us-east",
            maxInstances=10,
            labels={"provider": "local"},
        ),
        state=cp_state,
    )
    node_b = register_node(
        payload=RegisterNodePayload(
            name="node-policy-b",
            address="10.40.0.11",
            region="us-east",
            maxInstances=10,
            labels={"provider": "local"},
        ),
        state=cp_state,
    )

    for slug, preferred in [
        ("policy-a-1", node_a.id),
        ("policy-b-1", node_b.id),
        ("policy-b-2", node_b.id),
    ]:
        job = provision_instance(
            payload=ProvisionInstancePayload(
                slug=slug,
                customer=f"Customer {slug}",
                environment="prod",
                region="us-east",
                channel="stable",
                preferredNodeId=preferred,
                dryRun=True,
            ),
            settings=cp_app.state.settings,
            state=cp_state,
        )
        assert job.status == "succeeded"

    cp_state.placement_policy = "binpack"
    binpack = provision_instance(
        payload=ProvisionInstancePayload(
            slug="policy-pick-binpack",
            customer="Policy Binpack",
            environment="prod",
            region="us-east",
            channel="stable",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert binpack.nodeId == node_b.id

    cp_state.placement_policy = "spread"
    spread = provision_instance(
        payload=ProvisionInstancePayload(
            slug="policy-pick-spread",
            customer="Policy Spread",
            environment="prod",
            region="us-east",
            channel="stable",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert spread.nodeId == node_a.id


def test_placement_headroom_reserves_capacity(cp_state: ControlPlaneState, cp_app) -> None:
    cp_state.placement_headroom_slots = 1
    drain_node(
        node_id="node-001",
        payload=NodeActionPayload(reason="isolate headroom test"),
        state=cp_state,
    )
    node = register_node(
        payload=RegisterNodePayload(
            name="node-headroom",
            address="10.50.0.10",
            region="us-east",
            maxInstances=2,
            labels={"provider": "local"},
        ),
        state=cp_state,
    )

    first = provision_instance(
        payload=ProvisionInstancePayload(
            slug="headroom-first",
            customer="Headroom First",
            environment="prod",
            region="us-east",
            channel="stable",
            preferredNodeId=node.id,
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert first.status == "succeeded"

    with pytest.raises(HTTPException) as exc:
        provision_instance(
            payload=ProvisionInstancePayload(
                slug="headroom-second",
                customer="Headroom Second",
                environment="prod",
                region="us-east",
                channel="stable",
                preferredNodeId=node.id,
                dryRun=True,
            ),
            settings=cp_app.state.settings,
            state=cp_state,
        )
    assert exc.value.status_code == 400
    assert "preflight failed" in str(exc.value.detail)


def test_stale_heartbeat_marks_node_offline(cp_state: ControlPlaneState) -> None:
    node = register_node(
        payload=RegisterNodePayload(
            name="node-stale",
            address="10.60.0.10",
            region="us-east",
            maxInstances=2,
            labels={"provider": "local"},
        ),
        state=cp_state,
    )

    cp_state.node_stale_heartbeat_seconds = 60
    stale_time = (
        (datetime.now(tz=UTC) - timedelta(minutes=30))
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    with cp_state.db.session() as session:
        db_node = session.get(CPNode, node.id)
        assert db_node is not None
        db_node.last_heartbeat = stale_time
        db_node.status = "active"

    nodes = get_nodes(state=cp_state)
    stale = next(item for item in nodes if item.id == node.id)
    assert stale.status == "offline"


def test_delete_instance_removes_records_and_decrements_node(
    cp_state: ControlPlaneState, cp_app
) -> None:
    before = get_node(node_id="node-001", state=cp_state).currentInstances
    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="delete-me",
            customer="Delete Me",
            environment="prod",
            region="us-east",
            channel="stable",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.status == "succeeded"
    assert job.instanceId is not None
    during = get_node(node_id="node-001", state=cp_state).currentInstances
    assert during == before + 1

    cp_state.provisioning = _DestroyOkExecutor()  # type: ignore[assignment]
    deleted = delete_instance(
        instance_id=job.instanceId,
        payload=DeleteInstancePayload(reason="cleanup test", keepData=False),
        state=cp_state,
    )
    assert deleted.status == "deleted"
    assert deleted.instanceId == job.instanceId
    assert deleted.slug == "delete-me"

    items, _total = cp_state.get_instances(
        search="delete-me",
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=20,
    )
    assert items == []
    assert cp_state.get_instance_placement(job.instanceId) is None
    node = get_node(node_id="node-001", state=cp_state)
    assert node.currentInstances == before


def test_delete_instance_raises_on_destroy_failure(cp_state: ControlPlaneState, cp_app) -> None:
    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="delete-fail",
            customer="Delete Fail",
            environment="prod",
            region="us-east",
            channel="stable",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.instanceId is not None

    cp_state.provisioning = _DestroyFailExecutor()  # type: ignore[assignment]
    try:
        delete_instance(
            instance_id=job.instanceId,
            payload=DeleteInstancePayload(reason="cleanup test", keepData=False),
            state=cp_state,
        )
    except HTTPException as exc:
        assert exc.status_code == 502
        assert "destroy failed" in str(exc.detail)
    else:
        raise AssertionError("expected delete_instance to fail")


def test_delete_instance_passes_keep_database_and_dns(cp_state: ControlPlaneState, cp_app) -> None:
    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="delete-flags",
            customer="Delete Flags",
            environment="prod",
            region="us-east",
            channel="stable",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.instanceId is not None

    capture = _DestroyCaptureExecutor()
    cp_state.provisioning = capture  # type: ignore[assignment]
    delete_instance(
        instance_id=job.instanceId,
        payload=DeleteInstancePayload(
            reason="cleanup test",
            keepData=False,
            keepDatabase=True,
            keepDns=True,
        ),
        state=cp_state,
    )
    assert len(capture.calls) == 1
    assert capture.calls[0]["keep_database"] is True
    assert capture.calls[0]["keep_dns"] is True


def test_rollout_config_overrides_provision_images(cp_state: ControlPlaneState, cp_app) -> None:
    config = cp_state.update_rollout_config(
        stable_api_image="api:stable-2026.02",
        stable_ui_image="ui:stable-2026.02",
        beta_api_image="api:beta-2026.02",
        beta_ui_image="ui:beta-2026.02",
    )
    assert config.stable.apiImage == "api:stable-2026.02"
    assert config.beta.uiImage == "ui:beta-2026.02"

    capture = _CaptureProvisionExecutor()
    cp_state.provisioning = capture  # type: ignore[assignment]

    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="rollout-override",
            customer="Rollout Override",
            environment="prod",
            region="us-east",
            channel="beta",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.status == "succeeded"
    assert len(capture.calls) == 1
    assert capture.calls[0]["api_image_override"] == "api:beta-2026.02"
    assert capture.calls[0]["ui_image_override"] == "ui:beta-2026.02"
    assert capture.calls[0]["profile"] == "standard"


def test_provision_profile_passed_to_executor(cp_state: ControlPlaneState, cp_app) -> None:
    capture = _CaptureProvisionExecutor()
    cp_state.provisioning = capture  # type: ignore[assignment]

    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="profile-test",
            customer="Profile Test",
            environment="prod",
            region="us-east",
            channel="stable",
            profile="high-memory",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.status == "succeeded"
    assert job.profile == "high-memory"
    assert len(capture.calls) == 1
    assert capture.calls[0]["profile"] == "high-memory"


def test_provision_instance_request_overrides_images(cp_state: ControlPlaneState, cp_app) -> None:
    capture = _CaptureProvisionExecutor()
    cp_state.provisioning = capture  # type: ignore[assignment]

    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="override-images",
            customer="Override Images",
            environment="prod",
            region="us-east",
            channel="stable",
            profile="standard",
            apiImageOverride="api:manual-override",
            uiImageOverride="ui:manual-override",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.status == "succeeded"
    assert len(capture.calls) == 1
    assert capture.calls[0]["api_image_override"] == "api:manual-override"
    assert capture.calls[0]["ui_image_override"] == "ui:manual-override"


def test_live_provision_requires_approval_ref() -> None:
    try:
        ProvisionInstancePayload(
            slug="live-no-approval",
            customer="Live No Approval",
            environment="prod",
            region="us-east",
            channel="stable",
            profile="standard",
            dryRun=False,
        )
    except ValidationError as exc:
        assert "approvalRef is required for live provisioning" in str(exc)
    else:
        raise AssertionError("expected ValidationError for missing approvalRef on live run")


def test_provision_idempotency_key_reuses_job(cp_state: ControlPlaneState, cp_app) -> None:
    first = provision_instance(
        payload=ProvisionInstancePayload(
            slug="idempotent",
            customer="Idempotent Co",
            environment="prod",
            region="us-east",
            channel="stable",
            profile="standard",
            idempotencyKey="idem-00000001",
            preferredNodeId="node-001",
            dryRun=False,
            approvalRef="APP-1",
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    second = provision_instance(
        payload=ProvisionInstancePayload(
            slug="idempotent",
            customer="Idempotent Co",
            environment="prod",
            region="us-east",
            channel="stable",
            profile="standard",
            idempotencyKey="idem-00000001",
            preferredNodeId="node-001",
            dryRun=False,
            approvalRef="APP-1",
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert first.id == second.id


def test_cancel_pending_provisioning_job(cp_state: ControlPlaneState, cp_app) -> None:
    cp_state.provision_async_enabled = True
    queued = provision_instance(
        payload=ProvisionInstancePayload(
            slug="cancel-me",
            customer="Cancel Me",
            environment="prod",
            region="us-east",
            channel="stable",
            profile="standard",
            preferredNodeId="node-001",
            idempotencyKey="idem-cancel-0001",
            dryRun=False,
            approvalRef="APP-CANCEL",
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert queued.status == "pending"
    canceled = cancel_provisioning_job(job_id=queued.id, state=cp_state)
    assert canceled.status == "failed"
    assert canceled.cancelRequested is True


def test_cancel_running_provisioning_job_triggers_cleanup(
    cp_state: ControlPlaneState, cp_app
) -> None:
    executor = _CancelableProvisionExecutor()
    cp_state.provisioning = executor  # type: ignore[assignment]
    cp_state.provision_async_enabled = True
    cp_state.start_worker()
    try:
        queued = provision_instance(
            payload=ProvisionInstancePayload(
                slug="cancel-running",
                customer="Cancel Running",
                environment="prod",
                region="us-east",
                channel="stable",
                profile="standard",
                preferredNodeId="node-001",
                idempotencyKey="idem-cancel-running-01",
                dryRun=False,
                approvalRef="APP-CANCEL-RUNNING",
            ),
            settings=cp_app.state.settings,
            state=cp_state,
        )
        deadline = time() + 5
        current = queued
        while time() < deadline:
            current = get_provisioning_job(job_id=queued.id, state=cp_state)
            if current.status == "running":
                break
            sleep(0.1)
        assert current.status == "running"

        cancel_resp = cancel_provisioning_job(job_id=queued.id, state=cp_state)
        assert cancel_resp.cancelRequested is True

        while time() < deadline:
            current = get_provisioning_job(job_id=queued.id, state=cp_state)
            if current.status in {"failed", "succeeded"}:
                break
            sleep(0.1)
        assert current.status == "failed"
        assert current.error == "canceled by operator"
        assert len(executor.destroy_calls) == 1
        assert executor.destroy_calls[0]["keep_data"] is False
        assert executor.destroy_calls[0]["keep_database"] is False
        assert executor.destroy_calls[0]["keep_dns"] is False
    finally:
        cp_state.shutdown()


def test_heartbeat_records_capacity_snapshot(cp_state: ControlPlaneState) -> None:
    node = register_node(
        payload=RegisterNodePayload(
            name="node-capacity",
            address="10.70.0.10",
            region="us-east",
            maxInstances=20,
            labels={"provider": "local"},
        ),
        state=cp_state,
    )

    detail = heartbeat_node(
        node_id=node.id,
        payload=NodeHeartbeatPayload(
            cpuAllocatableMillicores=8000,
            cpuUsedMillicores=2400,
            memoryAllocatableMb=16384,
            memoryUsedMb=4096,
            diskAllocatableGb=500,
            diskUsedGb=120,
            instanceCount=6,
        ),
        state=cp_state,
    )

    assert detail.currentInstances == 6
    assert detail.latestCapacity is not None
    assert detail.latestCapacity.cpuAllocatableMillicores == 8000
    assert len(detail.capacitySnapshots) >= 1
    assert detail.capacitySnapshots[0].instanceCount == 6


def test_provision_preflight_reports_schedulable_node(cp_state: ControlPlaneState) -> None:
    activate_node(
        node_id="node-001",
        payload=NodeActionPayload(reason="preflight active"),
        state=cp_state,
    )
    preflight = provision_preflight(
        payload=ProvisionPreflightPayload(region="us-east"),
        state=cp_state,
    )
    assert preflight.schedulable is True
    assert preflight.selectedNodeId is not None


def test_provision_preflight_reports_unschedulable(cp_state: ControlPlaneState) -> None:
    drain_node(
        node_id="node-001",
        payload=NodeActionPayload(reason="preflight unschedulable"),
        state=cp_state,
    )
    preflight = provision_preflight(
        payload=ProvisionPreflightPayload(region="us-east"),
        state=cp_state,
    )
    assert preflight.schedulable is False
    assert any("no active" in reason for reason in preflight.reasons)


def test_database_endpoints_return_bound_databases(cp_state: ControlPlaneState, cp_app) -> None:
    job = provision_instance(
        payload=ProvisionInstancePayload(
            slug="db-endpoints",
            customer="DB Endpoints",
            environment="prod",
            region="us-east",
            channel="stable",
            preferredNodeId="node-001",
            dryRun=True,
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert job.instanceId is not None

    with cp_state.db.session() as session:
        row = session.get(CPInstanceDatabase, job.instanceId)
        if row is None:
            row = CPInstanceDatabase(
                instance_id=job.instanceId,
                database_name="tenant_db_endpoints",
                database_user="tenant_db_user",
                database_host="postgres.internal",
                database_port=5432,
                status="healthy",
                last_checked_at="2026-02-19T00:00:00Z",
                last_error=None,
                size_bytes=1024,
                num_backends=2,
                xact_commit=100,
                xact_rollback=1,
                blks_read=50,
                blks_hit=150,
                deadlocks=0,
                stats_reset="2026-02-19T00:00:00Z",
            )
            session.add(row)
        else:
            row.database_name = "tenant_db_endpoints"
            row.database_user = "tenant_db_user"
            row.database_host = "postgres.internal"
            row.database_port = 5432
            row.status = "healthy"
            row.last_checked_at = "2026-02-19T00:00:00Z"
            row.last_error = None
            row.size_bytes = 1024
            row.num_backends = 2
            row.xact_commit = 100
            row.xact_rollback = 1
            row.blks_read = 50
            row.blks_hit = 150
            row.deadlocks = 0
            row.stats_reset = "2026-02-19T00:00:00Z"

    entries = database_instances(refresh=False, state=cp_state)
    assert len(entries) >= 1
    mine = next(item for item in entries if item.instanceId == job.instanceId)
    assert mine.databaseName == "tenant_db_endpoints"
    assert mine.status == "healthy"
    assert mine.cacheHitRatio == 0.75

    overview = dashboard_database(refresh=False, state=cp_state)
    assert overview.totalDatabases >= 1
    assert overview.healthyDatabases >= 1
    assert overview.totalSizeBytes >= 1024


def test_live_provision_enqueues_and_worker_completes(cp_state: ControlPlaneState, cp_app) -> None:
    capture = _SlowCaptureProvisionExecutor()
    cp_state.provisioning = capture  # type: ignore[assignment]
    cp_state.provision_async_enabled = True
    cp_state.start_worker()
    try:
        queued = provision_instance(
            payload=ProvisionInstancePayload(
                slug="async-live",
                customer="Async Live",
                environment="prod",
                region="us-east",
                channel="stable",
                profile="standard",
                preferredNodeId="node-001",
                dryRun=False,
                approvalRef="TEST-ASYNC-001",
            ),
            settings=cp_app.state.settings,
            state=cp_state,
        )
        assert queued.status == "pending"

        deadline = time() + 5
        latest = queued
        while time() < deadline:
            latest = get_provisioning_job(job_id=queued.id, state=cp_state)
            if latest.status in {"succeeded", "failed"}:
                break
            sleep(0.1)
        assert latest.status == "succeeded"
        assert latest.instanceId is not None
        assert len(capture.calls) == 1
    finally:
        cp_state.shutdown()


def test_worker_reaps_stale_running_jobs(cp_state: ControlPlaneState) -> None:
    now = datetime.now(tz=UTC)
    with cp_state.db.session() as session:
        session.add(
            CPProvisioningJob(
                id="job-stale-running",
                slug="stale-running",
                status="running",
                created_at=(now - timedelta(minutes=15))
                .replace(microsecond=0)
                .isoformat()
                .replace("+00:00", "Z"),
                started_at=(now - timedelta(minutes=10))
                .replace(microsecond=0)
                .isoformat()
                .replace("+00:00", "Z"),
                finished_at=None,
                node_id="node-001",
                instance_id=None,
                tenant_url="https://stale-running.baseliner.online",
                dry_run=False,
                request_json={"slug": "stale-running"},
                logs_json=[],
                error=None,
            )
        )

    cp_state.provision_running_timeout_seconds = 60
    reaped = cp_state._reap_stale_running_jobs()
    assert reaped == 1

    latest = get_provisioning_job(job_id="job-stale-running", state=cp_state)
    assert latest.status == "failed"
    assert latest.error is not None and "running timeout exceeded" in latest.error

    steps = get_provisioning_job_steps(job_id="job-stale-running", state=cp_state)
    assert any(step.name == "worker_reaper" for step in steps)

    status = get_provisioning_reaper_status(state=cp_state)
    assert status.enabled is False
    assert status.lastRunAt is not None
    assert status.lastReapedCount == 1
    assert status.totalReapedCount >= 1


def test_environment_sync_targets_only_selected_environment(cp_state: ControlPlaneState) -> None:
    before_items, _ = cp_state.get_instances(
        search=None,
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=100,
    )
    before_non_prod = {
        item.id: item.syncStatus for item in before_items if item.environment != "prod"
    }

    result = trigger_environment_sync(
        payload=EnvironmentSyncRequest(
            environment="prod",
            reason="promote prod",
            force=False,
        ),
        state=cp_state,
    )

    assert result.environment == "prod"
    assert result.targeted >= 1
    assert result.updated >= 1
    assert result.skippedFrozen == 0

    items, _ = cp_state.get_instances(
        search=None,
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=100,
    )
    prod_statuses = [item.syncStatus for item in items if item.environment == "prod"]
    after_non_prod = {item.id: item.syncStatus for item in items if item.environment != "prod"}
    assert all(status == "pending" for status in prod_statuses)
    assert after_non_prod == before_non_prod


def test_environment_sync_skips_frozen_unless_included(cp_state: ControlPlaneState) -> None:
    items, _ = cp_state.get_instances(
        search=None,
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=100,
    )
    target = next(item for item in items if item.environment == "prod")
    cp_state.set_freeze(instance_id=target.id, frozen=True, reason="test freeze")

    skipped = trigger_environment_sync(
        payload=EnvironmentSyncRequest(
            environment="prod",
            reason="prod rollout",
            force=False,
            includeFrozen=False,
        ),
        state=cp_state,
    )
    assert skipped.skippedFrozen >= 1
    target_after_skip = cp_state.get_instance(target.id)
    assert target_after_skip.syncStatus == "frozen"

    included = trigger_environment_sync(
        payload=EnvironmentSyncRequest(
            environment="prod",
            reason="prod rollout include frozen",
            force=False,
            includeFrozen=True,
            includeInstanceIds=[target.id],
        ),
        state=cp_state,
    )
    assert included.updated == 1
    target_after_include = cp_state.get_instance(target.id)
    assert target_after_include.syncStatus == "pending"


def test_force_environment_sync_applies_latest_channel_revision(
    cp_state: ControlPlaneState,
) -> None:
    items, _ = cp_state.get_instances(
        search=None,
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=100,
    )
    target = next(item for item in items if item.environment == "prod")
    expected_revision = cp_state.revisions(channel=target.channel)[0].revision

    result = trigger_environment_sync(
        payload=EnvironmentSyncRequest(
            environment="prod",
            reason="force apply revision",
            force=True,
            includeInstanceIds=[target.id],
        ),
        state=cp_state,
    )
    assert result.updated == 1
    updated = cp_state.get_instance(target.id)
    assert updated.syncStatus == "synced"
    assert updated.lastRevision == expected_revision


def test_prod_environment_sync_includes_production_alias(cp_state: ControlPlaneState) -> None:
    with cp_state.db.session() as session:
        row = session.scalars(
            select(CPInstance).where(CPInstance.environment == "prod").limit(1)
        ).first()
        assert row is not None
        row.environment = "production"
        target_id = row.id

    result = trigger_environment_sync(
        payload=EnvironmentSyncRequest(
            environment="prod",
            reason="alias test",
            force=True,
        ),
        state=cp_state,
    )
    assert target_id in result.updatedInstanceIds


def test_environment_sync_matches_case_and_whitespace_variants(cp_state: ControlPlaneState) -> None:
    with cp_state.db.session() as session:
        row = session.scalars(
            select(CPInstance).where(CPInstance.environment == "prod").limit(1)
        ).first()
        assert row is not None
        row.environment = " Production "
        target_id = row.id

    result = trigger_environment_sync(
        payload=EnvironmentSyncRequest(
            environment="prod",
            reason="case whitespace alias",
            force=True,
        ),
        state=cp_state,
    )
    assert target_id in result.updatedInstanceIds


def test_update_instance_metadata_updates_environment_and_labels(
    cp_state: ControlPlaneState,
) -> None:
    items, _ = cp_state.get_instances(
        search=None,
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=20,
    )
    target = items[0]

    updated = update_instance_metadata(
        instance_id=target.id,
        payload=UpdateInstanceMetadataPayload(
            reason="retag tenant",
            environment="dev",
            labels={"tier": "gold", "owner": "ops"},
        ),
        state=cp_state,
    )

    assert updated.environment == "dev"
    assert updated.labels == {"tier": "gold", "owner": "ops"}
