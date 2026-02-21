# Control Node Agent

`control-node-agent` is a lightweight host-side heartbeat loop that:

1. Registers the node in control-plane (if missing)
2. Collects k3s node capacity/usage signals
3. Posts `/nodes/{node_id}/heartbeat` on an interval

This is the source of truth for node `active` state. Nodes transition to `offline` when heartbeat is stale and back to `active` when heartbeat resumes.

## Compose service

The service is defined in `docker-compose.yml` as `control-node-agent`.

Key env vars:

- `CONTROL_NODE_NAME` (default `k3s-localhost`)
- `CONTROL_NODE_ADDRESS` (set to host routable IP)
- `CONTROL_NODE_REGION` (for scheduling affinity)
- `CONTROL_NODE_MAX_INSTANCES`
- `CONTROL_NODE_HEARTBEAT_INTERVAL_SECONDS`
- `CONTROL_NODE_K8S_NODE_NAME` (default `localhost`)
- `CONTROL_NODE_K8S_API_SERVER` (set when kubeconfig server is not reachable from container namespace)

## DNS hook integration

Provisioning supports optional DNS lifecycle hooks:

- `CONTROL_DNS_UPSERT_HOOK` (default `none`)
- `CONTROL_DNS_DELETE_HOOK` (default `none`)
- `CONTROL_DNS_RETRY_ATTEMPTS`
- `CONTROL_DNS_RETRY_BACKOFF_SECONDS`

When hooks are `none`, control-plane records DNS as externally managed and still emits DNS steps in provisioning logs for visibility.

## Node onboarding token lifecycle

Control-plane now supports token lifecycle visibility and revocation for safer node joins:

- `POST /nodes/onboarding/tokens` issues one-time onboarding token + bootstrap script.
- `GET /nodes/onboarding/tokens` lists issued tokens with status:
  - `active`, `expired`, `used`, `revoked`
- `POST /nodes/onboarding/tokens/{token_id}/revoke` revokes an unused/active token.

The Nodes UI surfaces this directly in the onboarding modal so stale tokens can be cleaned up before host handoff.
