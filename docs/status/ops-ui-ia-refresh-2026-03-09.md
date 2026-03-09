# Ops UI IA Refresh - 2026-03-09

## Summary

Ops navigation and page structure were reorganized so operators can distinguish between:

- `Operations`: immediate tenant/device intervention and live operational state
- `Workflows`: recurring automation, update approval policy, and configuration that persists

## User-visible changes

- Ops is now a first-class shell navigation destination.
- The Ops section rail now sits on the right side on desktop and above content on smaller screens.
- The old `/ops/maintenance` concept is replaced by:
  - `/ops/operations`
  - `/ops/workflows`
- `/ops/maintenance` now redirects to `/ops/operations` for compatibility.
- The old mixed maintenance surface is split so:
  - prune, audit windows, manual update actions, update offers, and update command activity live in `Operations`
  - schedules and update approval/default policy live in `Workflows`

## Notes

- Device-specific update execution still remains available from device detail and is intentionally not duplicated as a full control plane inside Ops.
- This change is UI and information-architecture only; update-management APIs and payloads are unchanged.

## DB Check rollout

- Rolled on 2026-03-09 to `baseliner-dbcheck1771548489`
- UI image: `baseliner-ui:release-6c096c5c-20260309165133`
- Deployment: `baseliner-dbcheck1771548489-ui`
- Verification:
  - public root now serves `/assets/index-BlKYMQwG.js`
  - public Ops route chunks contain the new `Operations`, `Workflows`, and Ops rail copy
