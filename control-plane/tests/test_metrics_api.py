from __future__ import annotations

from baseliner_control_plane.main import heartbeat_node, metrics, register_node
from baseliner_control_plane.models import NodeHeartbeatPayload, RegisterNodePayload


def test_metrics_endpoint_exposes_prometheus_text(cp_state) -> None:
    node = register_node(
        payload=RegisterNodePayload(
            name="node-metrics",
            address="10.80.0.10",
            region="us-east",
            maxInstances=20,
            labels={"provider": "local"},
        ),
        state=cp_state,
    )
    heartbeat_node(
        node_id=node.id,
        payload=NodeHeartbeatPayload(
            cpuAllocatableMillicores=8000,
            cpuUsedMillicores=1200,
            memoryAllocatableMb=16384,
            memoryUsedMb=4096,
            diskAllocatableGb=500,
            diskUsedGb=100,
            instanceCount=5,
        ),
        state=cp_state,
    )

    response = metrics(state=cp_state)
    assert response.status_code == 200
    assert "text/plain" in response.media_type

    body = response.body.decode("utf-8")
    assert "baseliner_control_plane_instances_total" in body
    assert 'baseliner_control_plane_nodes_total{status="active"}' in body
    assert 'baseliner_control_plane_provisioning_jobs_total{status="succeeded"}' in body
    assert 'baseliner_control_plane_node_cpu_used_millicores{name="node-metrics"' in body
