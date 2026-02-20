# Control Plane Smoke Test

Use this to validate the end-to-end operator path:

1. Provision tenant instance
2. Wait for provisioning terminal status
3. Confirm instance record exists
4. Check database binding visibility
5. Deprovision tenant
6. Confirm tenant record removed

## Run

```bash
CONTROL_URL=https://control.baseliner.online \
CONTROL_ADMIN_KEY=... \
scripts/control_plane_smoke.sh
```

## Useful flags

- `SMOKE_DRY_RUN=true|false` (default `false`)
- `SMOKE_REGION=us-west-sea`
- `SMOKE_CHANNEL=stable|beta`
- `SMOKE_PROFILE=standard|high-memory|high-throughput`
- `SMOKE_TIMEOUT_SECONDS=300`

Example:

```bash
CONTROL_URL=https://control.baseliner.online \
CONTROL_ADMIN_KEY=... \
SMOKE_REGION=us-west-sea \
SMOKE_DRY_RUN=true \
scripts/control_plane_smoke.sh
```
