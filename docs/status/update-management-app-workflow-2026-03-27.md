# Update Management: First App-Centric Workflow

Date: `2026-03-27`
Owner: `codex`
Status: `live_verified`

## Trigger

- Continue the ownership/freshness track after inventory ownership and drill-through.
- Build the first operator surface that answers application-level questions without making the operator jump between Device Detail `Updates` and `Inventory`.

## Implementation Outcome

- Device Detail `Updates`
  - now includes an `Applications` table that joins:
    - installed-software inventory from `preflight_summary`
    - cached winget update offers
    - application ownership state
    - maintenance intent
  - the unified rows answer:
    - is it installed?
    - is an update currently cached?
    - who owns it?
    - how is it meant to be maintained?
- The table preserves the existing ownership drill-through:
  - `Library item`
  - `Policy` when the effective-policy metadata can safely identify a usable source resource/page

## Result

- Device Detail now has a real first app-centric workflow, not just adjacent inventory and update tables.
- This is still device-scoped and intentionally narrow:
  - it does not yet replace the broader Library or Policy surfaces
  - it does not yet exist on fleet/reporting surfaces
  - it still depends on name-based inventory joins when no stable package identifier exists

## Files

- `ui/src/pages/DeviceDetailPage.tsx`
- `ui/src/pages/DeviceDetailPage.test.ts`
- `ui/e2e/device-detail.visual.spec.ts`
- `docs/reference/update-patch-management-spec.md`
- `docs/status/update-management-current-step-2026-03-27.md`
- `TODO.md`

## Verification

- `cd /opt/baseliner/ui && npx vitest run src/pages/DeviceDetailPage.test.ts --reporter=basic`
  - Result: `pass`
- `cd /opt/baseliner/ui && npm run build`
  - Result: `pass`
- `cd /opt/baseliner/ui && npx playwright test e2e/device-detail.visual.spec.ts --config playwright.config.ts`
  - Result: `pass`

## DB Check Validation

- Tenant:
  - `b1002faf-9dae-4f94-a233-e9d51224d0aa`
- Live devices checked:
  - `DESKTOP-B0L3E30` (`1a043866-3c79-4bd7-9a80-641ee4e52a0b`)
  - `DESKTOP-FTVVO4A` (`8a587fe2-0f87-46f5-a6cd-1fdd3bddbca4`)
- Initial live captures:
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27/desktop-b0l3e30-updates-full.png`
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27/desktop-ftvvo4a-updates-full.png`
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27/desktop-b0l3e30-summary.txt`
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27/desktop-ftvvo4a-summary.txt`
- Final live verification after rollout `be053b91`:
  - recent offers now render as `Fresh` with numeric age on both devices
  - the `Applications` table is bounded by default on both devices
  - the heavier device now shows `Showing the first 12 of 209 applications` with `Show all 209`
- Final live captures:
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/desktop-b0l3e30-updates-full.png`
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/desktop-ftvvo4a-updates-full.png`
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/desktop-b0l3e30-summary.txt`
  - `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-27-fixed/desktop-ftvvo4a-summary.txt`

## Validation Findings

- `DESKTOP-B0L3E30`
  - `63 apps`
  - `4 with updates`
  - `4 managed`
  - `5` cached offers
  - final UI state: `Showing the first 12 of 63 applications`, `Show all 63`
- `DESKTOP-FTVVO4A`
  - `209 apps`
  - `17 with updates`
  - `5 managed`
  - `18` cached offers
  - final UI state: `Showing the first 12 of 209 applications`, `Show all 209`
- Follow-up issues from the first live pass are now resolved:
  - `BUG-20260327-011`
  - `BUG-20260327-012`
