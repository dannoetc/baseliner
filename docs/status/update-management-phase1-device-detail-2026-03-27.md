# Update Management Phase 1 - Device Detail Slice

Date: `2026-03-27`
Owner: `codex`
Status: `local_verified`

## Trigger

- Execute the first implementation slice from the update/patch management plan.
- Start with the lowest-risk surface that already has the needed data joins: device detail `Updates`.

## Scope

- Surface cached-offer freshness so operators can tell whether update data is fresh, aging, or stale.
- Surface application ownership on detected update offers by joining:
  - effective policy `winget.package` resources
  - Software Library metadata
  - device-specific update offers
- Keep this slice frontend-first and avoid a backend contract change.

## Implementation Outcome

- `DeviceDetailPage` now classifies each cached offer as `Fresh`, `Aging`, or `Stale`.
- `winget` offers now show one of:
  - `Managed by policy`
  - `Library managed`
  - `Ad hoc`
- `windows_update` offers are explicitly labeled `Windows Update` instead of being mixed into application ownership semantics.
- The updates rail now summarizes:
  - policy-managed offer count
  - library-only offer count
  - stale offer count
  - newest/oldest cached-offer age
- Patch posture messaging now warns when stale cached offers are present.

## Files

- `ui/src/pages/DeviceDetailPage.tsx`
- `ui/src/pages/DeviceDetailPage.module.css`
- `ui/src/pages/DeviceDetailPage.test.ts`
- `TODO.md`

## Verification Snapshot

- `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
  - Result: `pass`
- `npm --prefix /opt/baseliner/ui run build`
  - Result: `pass`

## Remaining Gap After This Slice

- Installed-software inventory still does not carry the same ownership model.
- There is still no direct drill-through from an owned update offer to the exact Software Library item or policy assignment.
- Freshness is inferred from cached offer timestamps; there is still no backend/UI SLA model yet.
