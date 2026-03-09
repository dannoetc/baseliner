# Ops UI IA Refresh - 2026-03-09

## Summary

Ops navigation and page structure were reorganized so operators can distinguish between:

- `Operations`: immediate tenant/device intervention and live operational state
- `Workflows`: recurring automation, update approval policy, and configuration that persists

## User-visible changes

- Ops is now a first-class shell navigation destination.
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
