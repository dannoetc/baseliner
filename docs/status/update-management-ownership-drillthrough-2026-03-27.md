# Update Management: Ownership Drill-Through

Date: `2026-03-27`
Owner: `codex`
Status: `local_verified`

## Trigger

- Continue the ownership/freshness track after the inventory-label slice.
- Replace badge-only ownership states on Device Detail with real drill-through into the existing Library and Policy surfaces.

## Implementation Outcome

- Device Detail `Updates`
  - managed offers now expose direct links to the owning Software Library item when a library match exists
  - policy-managed offers also link into the owning policy page, and into the specific resource when compiled policy metadata preserves a usable `resource_id`
- Device Detail `Inventory`
  - policy-managed and library-managed installed-software rows now expose the same drill-through links
- Software Library
  - `SoftwareLibraryPage` now honors `softwareId` and `softwareScope` from the URL, so Device Detail can land on the intended item instead of a generic library list

## Result

- Device Detail ownership is no longer just descriptive.
- Operators can move directly from:
  - installed app -> library item
  - managed offer -> library item
  - policy-managed offer -> policy page/resource when available
- Remaining limitation:
  - inventory matching is still name-based because `preflight_summary.installed_software.items[]` still has no stable package identifier
  - policy-resource deep links fall back to the policy page when compiled metadata cannot safely map back to a source `resource_id`

## Files

- `ui/src/components/library/PreflightReportViewer.tsx`
- `ui/src/pages/DeviceDetailPage.tsx`
- `ui/src/pages/SoftwareLibraryPage.tsx`
- `ui/src/pages/DeviceDetailPage.test.ts`
- `ui/e2e/device-detail.visual.spec.ts`
- `docs/reference/update-patch-management-spec.md`
- `docs/status/update-management-current-step-2026-03-27.md`
- `docs/status/update-management-inventory-ownership-2026-03-27.md`
- `TODO.md`

## Verification

- `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
  - Result: `pass`
- `cd /opt/baseliner/ui && npm run build`
  - Result: `pass`
- `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts`
  - Result: `pass`

## Next Step

- Build the first app-centric workflow so operators can review installed state, available updates, ownership, and rollout intent in one surface instead of jumping between device-local tabs.
