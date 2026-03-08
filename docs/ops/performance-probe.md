# Launch Performance Probe

Use [`scripts/http_probe.py`](/home/dn/baseliner/scripts/http_probe.py) to capture a lightweight latency baseline for launch-critical routes before and after deploys.

## What it covers

- repeated HTTP probes with optional concurrency
- p50 / p95 / p99 latency summary
- status-code distribution
- simple non-zero exit when any request fails

This is not a full soak/load framework. It is the fast operator check that should run before and after launch candidate rollouts.

## Example: control-plane readiness

```bash
python scripts/http_probe.py \
  https://baseliner.online/api/readyz \
  --count 30 \
  --warmup 5
```

## Example: authenticated control-plane list path

```bash
python scripts/http_probe.py \
  https://baseliner.online/api/instances?page=1&pageSize=50 \
  --count 40 \
  --warmup 5 \
  --header "X-Control-Admin-Key: ${CONTROL_ADMIN_KEY}"
```

## Example: tenant admin list path

```bash
python scripts/http_probe.py \
  "https://api-dbcheck1771548489.baseliner.online/api/v1/admin/devices?limit=50&offset=0" \
  --count 40 \
  --warmup 5 \
  --header "X-Admin-Key: ${CONTROL_K8S_BASELINER_ADMIN_KEY}" \
  --header "X-Tenant-ID: b1002faf-9dae-4f94-a233-e9d51224d0aa"
```

## Launch baseline expectations

- `readyz` and other health paths should remain comfortably sub-second at p95.
- list/detail routes used by operators should stay stable before and after deploy; any large p95/p99 regression needs explanation before rollout continues.
- failing requests should block promotion until the failure mode is understood.

## Next step

Store captured JSON output in `docs/status/` or a deployment change record when the numbers influence launch decisions.
