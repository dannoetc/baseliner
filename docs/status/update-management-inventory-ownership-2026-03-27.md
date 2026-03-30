# Update Management: Inventory Ownership Enrichment

Date: `2026-03-27`
Owner: `codex`
Status: `local_verified`

## Context

This is step 3 of the regenerated plan from `docs/status/update-management-plan-refresh-2026-03-27.md`:

> 3. Extend the same model into installed-software inventory.
>    - Apply the same ownership states.
>    - Make inventory and update rows point to the same ownership vocabulary.

Steps 1 (BUGS.md entries) and 2 (API ownership/freshness enrichment, BUG-20260327-005) are complete.

## Data Model

### Where inventory lives

Installed software inventory is **not a persistent DB table**. It is embedded as JSON in
`DeviceCommandRecord.output` for commands of `op = 'preflight_summary'`. The data shape is:

```
preflight_data.installed_software.items[] = {
  name: string,
  version: string,
  publisher: string,
  install_date: string,
  uninstall_string: string,
}
```

Critically: **no winget package ID** is present in inventory items. Matching to the
Software Library can only be by normalized name.

### Where it renders

`ui/src/components/library/PreflightReportViewer.tsx`
- Standalone component — receives `data: PreflightData` and `rawJson: string`
- Renders a Software tab with a filterable `<Table>` of installed items
- Currently: Name / Version / Publisher / Install date columns only — **no ownership column**

Called from `DeviceDetailPage.tsx:2242` inside `<Tabs.Panel value="inventory">`.

### Existing lookup infrastructure (in DeviceDetailPage.tsx)

- `softwareLibraryLookup` — already computed in `DeviceDetailPage`, keyed by:
  - `byWingetId: Map<string, SoftwareLibraryListItem>` — not useful for inventory (no winget ID)
  - `byName: Map<string, SoftwareLibraryListItem>` — **useful** for name-based inventory matching
- `policyManagedWingetIds: Set<string>` — policy-managed winget package IDs.
  For inventory items, cannot directly query this (no winget ID). However, if a name
  matches a library item AND that item's `winget_id` is in `policyManagedWingetIds`,
  state → `managed_by_policy`. Otherwise if name-matched but not policy-gated → `library_managed`.

## Implementation Outcome

- `ui/src/components/library/PreflightReportViewer.tsx`
  - accepts an optional `softwareLookup` prop so the viewer can stay standalone outside Device Detail
  - resolves installed-software ownership with the same vocabulary used on the updates tab:
    - `Managed by policy`
    - `Library managed`
    - `Ad hoc`
  - renders an `Ownership` column when lookup context is present
- `ui/src/pages/DeviceDetailPage.tsx`
  - passes the existing Software Library name lookup and policy-managed `winget.package` ids into the inventory viewer
  - reuses the same already-fetched context from the updates tab instead of adding another query
- `ui/e2e/device-detail.visual.spec.ts`
  - now covers the inventory tab with policy-managed, library-managed, and ad hoc installed-software rows
- `ui/src/pages/DeviceDetailPage.test.ts`
  - covers the name-matched ownership resolution helper for inventory rows

## Result

- Device Detail `Inventory` now uses the same ownership vocabulary as Device Detail `Updates`.
- Operators can distinguish installed software that is:
  - already governed by policy
  - present in Software Library but not assigned
  - only showing up as raw inventory
- This is still a device-scoped slice.
- Direct drill-through was completed immediately after this step in `docs/status/update-management-ownership-drillthrough-2026-03-27.md`.

## Files to Touch

| File | Change |
|------|--------|
| `ui/src/components/library/PreflightReportViewer.tsx` | Add `softwareLookup` prop, ownership resolution, ownership column |
| `ui/src/pages/DeviceDetailPage.tsx` | Pass `softwareLookup` to `PreflightReportViewer` |
| `ui/src/pages/DeviceDetailPage.test.ts` | Add inventory ownership helper coverage |
| `ui/e2e/device-detail.visual.spec.ts` | Add inventory ownership visual coverage |
| `TODO.md` | Update inventory-ownership progress |
| `docs/reference/update-patch-management-spec.md` | Record the shipped slice and remaining gaps |
| `docs/status/update-management-inventory-ownership-2026-03-27.md` | This file |

## Verification

- `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
- `cd /opt/baseliner/ui && npm run build`
- `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts`

## Notes

- Name-based matching is inherently fuzzy. A library item named `Mozilla Firefox` will match an
  inventory item named `Mozilla Firefox` but not `Firefox`.
- Inventory still has no stable package identifier in the preflight payload, so this slice remains
  UI-side enrichment rather than a server-backed ownership contract.
- The next coherent step is the app-centric workflow that merges installed state, available updates,
  and policy assignment into one operator surface.
