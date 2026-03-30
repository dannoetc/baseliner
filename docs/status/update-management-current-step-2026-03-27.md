# Update Management Current Step

Date: `2026-03-27`
Owner: `codex`
Status: `coverage_metrics_live_verified`

## Current Step

- Completed:
  - hardened the shipped Device Detail ownership/freshness slice
  - fixed the hidden 8-row offer-table truncation with explicit overflow disclosure
  - stopped unresolved `winget` offers from collapsing into `Ad hoc`
  - moved update ownership/freshness enrichment into the server contract
  - extended the same ownership vocabulary into Device Detail installed-software inventory
  - added direct drill-through from Device Detail ownership states into Software Library and Policy Detail
  - built the first app-centric workflow on Device Detail `Updates`
  - expanded the app-centric workflow into the admin maintenance `Updates` surface with a bounded `Applications needing attention` table
  - added ownership/freshness treatment to the maintenance raw offer table itself
  - ported the same applications-first workflow into `OperationsPanel`, the actual `/ops/operations` route
  - added dedicated routed-surface regression coverage for grouped applications, library drill-through, and bounded disclosure
  - live-validated `/ops/operations` on tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`
  - added a coverage summary alert and shortened repeated row copy so the routed surface reads faster with real tenant data
  - rolled the sharpened coverage pass to DB Check and re-validated the same routed surface live
  - added onboarding suggestions for `Ad hoc` applications on the routed `/ops/operations` surface, including a direct handoff into Software Library
  - rolled the onboarding slice to DB Check and verified it live on the required tenant
  - added stronger coverage metrics ahead of the grouped applications table so the routed surface now quantifies policy-managed, library-backed, and ad hoc exposure before row-by-row inspection
  - rolled the coverage-metrics slice to DB Check from clean-tree commit `3913baa7` and verified it live on the required tenant
- Verified locally:
  - `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
  - `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts`
  - `cd /opt/baseliner/ui && npx vitest run src/components/admin/UpdatesPanel.test.tsx --reporter=basic`
  - `cd /opt/baseliner/ui && npx vitest run src/components/admin/OperationsPanel.test.tsx --reporter=basic`
  - `npm --prefix /opt/baseliner/ui run build`
- Live DB Check validation completed on:
  - tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`
  - `DESKTOP-B0L3E30`
  - `DESKTOP-FTVVO4A`
  - artifacts under `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27/`
  - final post-fix artifacts under `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/`
  - routed operations artifacts under `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-28-ops-route/`
  - coverage metrics artifacts under `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-30-coverage-metrics/`

## Current Position

- `BUG-20260327-004` is resolved.
- `BUG-20260327-005` is resolved.
- `BUG-20260327-011` is resolved.
- `BUG-20260327-012` is resolved.
- `BUG-20260328-001` is resolved.
- The next implementation step is:
  - improve suggestion priority rules so onboarding cues can distinguish one-off noise from recurring unmanaged work
  - then decide whether that priority model needs new server-side recurrence inputs

## Route Alignment Note

- `2026-03-28`: live route review found that `/ops/operations` renders `ui/src/components/admin/OperationsPanel.tsx`, not `MaintenancePanel`.
- `/ops/maintenance` currently redirects to `/ops/operations`, so the `UpdatesPanel` expansion was not the live operator path.
- `BUG-20260328-001` is now resolved: `OperationsPanel` carries the same applications-first ownership/freshness workflow and is locally verified.

## Planned Expansion Sequence

1. `Phase 2a`: broaden the shipped app-centric workflow into `ui/src/components/admin/UpdatesPanel.tsx`
   - add a bounded applications-oriented table to the maintenance surface
   - join cached offers with server-backed freshness and ownership labels
   - preserve direct drill-through into Software Library and Policy Detail where the current contracts allow it
   - keep the existing raw detected-offer table as supporting detail rather than the first read path

2. `Phase 2b`: sharpen the broader workflow after the expansion lands
   - improve coverage framing so operators can see what is managed, library-only, ad hoc, or unresolved at fleet scope
   - add onboarding cues for recurring unmanaged applications
   - strengthen coverage metrics so the surface explains the size of the governed, library-only, and ad hoc footprint without row-by-row reading
   - decide whether larger fleet views need pagination or server-side windowing instead of disclosure-only overflow

## Source Of Truth

- current spec:
  - `docs/reference/update-patch-management-spec.md`
- hardening snapshot:
  - `docs/status/update-management-device-detail-hardening-2026-03-27.md`
- inventory ownership snapshot:
  - `docs/status/update-management-inventory-ownership-2026-03-27.md`
- ownership drill-through snapshot:
  - `docs/status/update-management-ownership-drillthrough-2026-03-27.md`
- app-centric workflow snapshot:
  - `docs/status/update-management-app-workflow-2026-03-27.md`
- refreshed plan:
  - `docs/status/update-management-plan-refresh-2026-03-27.md`
- expansion plan:
  - `docs/status/update-management-expansion-plan-2026-03-28.md`
- maintenance expansion snapshot:
  - `docs/status/update-management-maintenance-expansion-2026-03-28.md`
- routed operations snapshot:
  - `docs/status/update-management-operations-route-alignment-2026-03-28.md`
- routed operations sharpening snapshot:
  - `docs/status/update-management-operations-sharpening-2026-03-28.md`
- onboarding suggestions snapshot:
  - `docs/status/update-management-onboarding-suggestions-2026-03-30.md`
- coverage metrics snapshot:
  - `docs/status/update-management-coverage-metrics-2026-03-30.md`
- tracked backlog item:
  - `TODO.md` (`Integrate application inventory with update ownership and explicit policy-managed state`)
