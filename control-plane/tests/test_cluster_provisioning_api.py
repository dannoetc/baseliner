from __future__ import annotations

from baseliner_control_plane.data import ControlPlaneState
from baseliner_control_plane.main import (
    activate_node,
    decommission_node,
    drain_node,
    get_instance_placement,
    get_node,
    get_nodes,
    get_provisioning_job,
    get_provisioning_job_steps,
    get_provisioning_jobs,
    move_instance,
    provision_instance,
    register_node,
    retry_provisioning_job,
)
from baseliner_control_plane.models import (
    MoveInstancePayload,
    NodeActionPayload,
    ProvisionInstancePayload,
    RegisterNodePayload,
)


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
