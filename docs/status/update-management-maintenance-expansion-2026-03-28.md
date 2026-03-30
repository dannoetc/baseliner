# Update Management Maintenance Expansion

Date: `2026-03-28`
Owner: `codex`
Status: `expanded_but_not_routed`

## What Landed

- Expanded the app-centric update workflow into `ui/src/components/admin/UpdatesPanel.tsx`.
- Added an `Applications needing attention` table ahead of the raw offer table.
- Grouped loaded `winget` offers by application so operators can review:
  - ownership
  - freshness
  - affected device count
  - maintenance next step
- Added Software Library drill-through where the update-offer contract already exposes a resolvable library item.
- Kept the raw `Detected update offers` table in place as the device-level evidence view and added ownership/freshness treatment there too.
- Kept the broader surface bounded with `Show all` / `Show fewer` instead of rendering an unbounded applications table.

## Verification

- `cd /opt/baseliner/ui && npx vitest run src/components/admin/UpdatesPanel.test.tsx --reporter=basic`
- `npm --prefix /opt/baseliner/ui run build`

## Current Limit

- The first broader expansion landed in `ui/src/components/admin/UpdatesPanel.tsx`, but live route review later confirmed that `/ops/operations` renders `OperationsPanel` instead.
- This broader workflow is still offers-first, not a full fleet inventory join. The maintenance surface does not yet have fleet-wide installed-software inventory, so the grouped application view is based on loaded `winget` offer rows rather than a full installed-state model.
- Policy drill-through is still richer on Device Detail because that page has effective-policy compilation context that the maintenance surface does not.

## Next Step

- Align the same workflow with `OperationsPanel`, then validate the routed `/ops/operations` surface in DB Check before the `Phase 2b` sharpening pass:
  - clearer managed/unmanaged coverage framing
  - update-to-policy onboarding suggestions
  - decide whether the broader surface now needs pagination or server-driven windowing
