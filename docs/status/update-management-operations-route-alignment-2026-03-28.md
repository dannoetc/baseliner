# Update Management Operations Route Alignment

Date: `2026-03-28`
Owner: `codex`
Status: `local_verified`

## What Changed

- Confirmed that the live admin route `/ops/operations` renders `ui/src/components/admin/OperationsPanel.tsx`.
- Ported the applications-first update workflow from the maintenance `UpdatesPanel` into `OperationsPanel`.
- Added an `Applications needing attention` table to the routed surface so operators can review:
  - grouped `winget` applications
  - ownership
  - freshness
  - device count
  - maintenance next step
- Preserved the raw `Detected update offers` table as supporting evidence and added ownership/freshness treatment there too.
- Preserved direct Software Library drill-through where the current offer contract can resolve the owning item.

## Why This Step Mattered

- The earlier broader expansion existed in the repo but not on the live route operators actually use.
- Without this alignment, DB Check validation against `/ops/operations` would have been validating the old raw-offers-first experience instead of the intended workflow.

## Verification

- `cd /opt/baseliner/ui && npx vitest run src/components/admin/OperationsPanel.test.tsx --reporter=basic`
- `cd /opt/baseliner/ui && npm run build`

## Next Step

- Release the routed operations slice to DB Check.
- Validate `/ops/operations` live on tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`.
- Use that live review to drive the `Phase 2b` sharpening pass around coverage framing and onboarding suggestions.
