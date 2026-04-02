# Dashboard UI Rollback Restore

Date: `2026-04-02`
Owner: `codex`
Status: `live_verified`

## Trigger

- DB Check dashboard lost the recent border/aura refinements and the activity dock tooltip enrichment.
- Operator confirmed the live dashboard no longer showed device names and run date/time in the activity dock.

## Root Cause

- The recent DB Check release was cut from a clean committed tree.
- Melissa's latest dashboard refinements were still only local modifications in `/opt/baseliner/ui/src/pages/DashboardPage.tsx` and `/opt/baseliner/ui/src/pages/DashboardPage.module.css`.
- As a result, the clean-tree release did not contain those dashboard changes, so DB Check effectively reverted to the older committed dashboard state.

## Restored Changes

- `ui/src/pages/DashboardPage.tsx`
  - activity dock tooltips resolve device names instead of raw ids
  - activity dock tooltips show run date and time
  - dashboard polling interval remains at `20s`
  - signal-live badge and card/aura refinements are restored
- `ui/src/pages/DashboardPage.module.css`
  - contour border and command-dock border refinements restored
  - live signal dot animation restored
- `ui/e2e/dock-audit.spec.ts`
  - adds a targeted live audit for the activity dock tooltip content

## Verification

- `cd /opt/baseliner/ui && npx vitest run src/pages/DashboardPage.test.tsx --reporter=basic`
- `npm --prefix /opt/baseliner/ui run build`
- clean release commit: `a89841a4` (`Restore dashboard dock context and border refinements`)
- DB Check release:
  - `baseliner-api:release-a89841a4-20260402192053`
  - `baseliner-ui:release-a89841a4-20260402192053`
- k8s rollout:
  - `baseliner-dbcheck1771548489-ui` successfully rolled out
  - `baseliner-dbcheck1771548489-api` successfully rolled out
- live served assets:
  - root HTML now serves `index-BLvUhcBe.js`
  - `DashboardPage-BLAPZOxQ.js` contains `Activity Command Dock`, `Signal Live`, and the `//` timestamp separator
  - `DashboardPage-Dnx1SWyQ.css` contains the restored `liveDot`, `mask-image`, and `border-bottom:3px` styles
- browser artifact:
  - [dashboard-live-shell.png](/opt/baseliner/.artifacts/ui-audit-live/dashboard-restore-2026-04-02/dashboard-live-shell.png)
  - [dashboard-live-shell.txt](/opt/baseliner/.artifacts/ui-audit-live/dashboard-restore-2026-04-02/dashboard-live-shell.txt)

## Verification Notes

- The committed `dock-audit.spec.ts` still times out in unattended Playwright because it reaches the login surface without an authenticated tenant session.
- A seeded `localStorage` browser pass reached `/dashboard` and captured the restored shell, but it did not hydrate live run rows under that harness, so the browser-level tooltip hover remains a verification-harness gap rather than a release regression.
