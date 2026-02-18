from __future__ import annotations

from datetime import UTC, datetime, timedelta

from baseliner_control_plane.data import ControlPlaneState
from baseliner_control_plane.db import CPNode
from baseliner_control_plane.main import (
    activate_node,
    decommission_node,
    delete_instance,
    drain_node,
    get_instance_placement,
    get_instance_provisioning_job,
    get_node,
    get_nodes,
    get_provisioning_job,
    get_provisioning_job_steps,
    get_provisioning_jobs,
    heartbeat_node,
    move_instance,
    provision_instance,
    register_node,
    retry_provisioning_job,
)
from baseliner_control_plane.models import (
    DeleteInstancePayload,
    MoveInstancePayload,
    NodeActionPayload,
    NodeHeartbeatPayload,
    ProvisionInstancePayload,
    RegisterNodePayload,
)
from fastapi import HTTPException


class _DestroyOkExecutor:
    def destroy(self, slug: str, base_url: str, keep_data: bool):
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
    def destroy(self, slug: str, base_url: str, keep_data: bool):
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


class _CaptureProvisionExecutor:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def provision(
        self,
        slug: str,
        base_url: str,
        dry_run: bool,
        channel: str,
        api_image_override: str | None = None,
        ui_image_override: str | None = None,
    ):
        self.calls.append(
            {
                "slug": slug,
                "base_url": base_url,
                "dry_run": dry_run,
                "channel": channel,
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
    drain_node(
        node_id="node-001",
        payload=NodeActionPayload(reason="simulate no capacity"),
        state=cp_state,
    )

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

    activate_node(
        node_id="node-001",
        payload=NodeActionPayload(reason="capacity restored"),
        state=cp_state,
    )

    retried = retry_provisioning_job(job_id=failed_job.id, state=cp_state)
    assert retried.status == "succeeded"

    paged = get_provisioning_jobs(page=1, pageSize=25, state=cp_state)
    assert paged.total >= 2
    detail = get_provisioning_job(job_id=retried.id, state=cp_state)
    assert detail.id == retried.id
    steps = get_provisioning_job_steps(job_id=retried.id, state=cp_state)
    assert len(steps) >= 1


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

    second = provision_instance(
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
    assert second.status == "failed"
    assert second.error == "no active nodes with available capacity"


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
