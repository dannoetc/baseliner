# Device Pages UI Review - 2026-03-13

- Component: `ui-device-pages`
- Task manifest: `ops/coordination/tasks/2026-03-13-ui-device-pages-review.yaml`
- Packet: `ops/coordination/review-packets/2026-03-13-ui-device-pages-review.json`
- Synthesis: `ops/coordination/review-results/2026-03-13-ui-device-pages-synthesis.json`
- Signoff state: `implementation_verified`

## Evidence Used

- Pre-pass build:
  - `npm --prefix /opt/baseliner/ui run build`
- Pre-pass Playwright:
  - `npm --prefix /opt/baseliner/ui exec playwright test e2e/devices-list.visual.spec.ts e2e/device-detail.visual.spec.ts`
- Screenshot artifacts:
  - `.artifacts/ui-audit/devices-list-refactor.png`
  - `.artifacts/ui-audit/device-detail-mock-overview.png`
  - `.artifacts/ui-audit/device-detail-mock-history.png`
- Code paths:
  - `ui/src/pages/DevicesPage.tsx`
  - `ui/src/pages/DeviceDetailPage.tsx`
  - `ui/src/pages/logs/CommandExecutionModal.tsx`
  - `ui/src/components/status/StatusSignal.tsx`
  - `ui/src/lib/statusSignals.ts`

## Accepted Direction

- DeviceList:
  - Keep the current palette.
  - Make Lifecycle, Run, and Health identifiable by distinct shapes, not only color.
  - Normalize the Signals header styling and move explanation to a separate info affordance.
- DeviceDetail:
  - Treat the problem as duplicate status summaries rather than only weak typography.
  - Keep the hero actions, but reduce repeated status cards/bands.
  - Order the overview as current state, policy evidence, then recent evidence.
- Policy results:
  - Empty state should describe missing per-policy evidence from the latest run.
  - Do not imply rerun is always required.
- Recent activity / modal:
  - Simplify the preview card first.
  - Add optional device/source context to `CommandExecutionModal` if it stays low-risk.

## Implemented

- DeviceList:
  - Lifecycle, Run, and Health now use distinct success-state glyphs.
  - Signals header now uses standard header typography with a separate info trigger.
- DeviceDetail:
  - Overview now leads with a compact current-state card instead of repeating hero metrics.
  - Policy results remain central and the recent-activity preview is simpler and more legible.
  - Supporting metadata is pushed into a quieter Device profile rail.
- Command modal:
  - DeviceDetail can pass device/source launch context into `CommandExecutionModal`.

## Rejected Or Deferred

- No palette changes.
- No new gradients or decorative treatments.
- No broad modal redesign in the same batch.
- No backend/API expansion in the same batch.
- No playful status iconography.

## Required Post-Implementation Gate

- Re-run:
  - `npm --prefix /opt/baseliner/ui exec playwright test e2e/devices-list.visual.spec.ts e2e/device-detail.visual.spec.ts`
- Add or update:
  - Playwright capture for `Recent activity -> Command Execution modal` open state
- Update:
  - `BUGS.md` with fix/verification notes for any closed items
  - `TODO.md` if scope is split or deferred

## Verification Result

- Focused tests:
  - `npm --prefix /opt/baseliner/ui run test -- --run src/lib/statusSignals.test.ts src/pages/DeviceDetailPage.test.ts src/pages/logs/__tests__/CommandExecutionModal.test.tsx`
- Build:
  - `npm --prefix /opt/baseliner/ui run build`
- Playwright:
  - `npm --prefix /opt/baseliner/ui exec playwright test e2e/devices-list.visual.spec.ts e2e/device-detail.visual.spec.ts`
- Artifacts:
  - `.artifacts/ui-audit/devices-list-refactor.png`
  - `.artifacts/ui-audit/device-detail-mock-overview.png`
  - `.artifacts/ui-audit/device-detail-mock-history.png`
  - `.artifacts/ui-audit/device-detail-mock-command-modal.png`
- Result:
  - `pass`

## Live Rollout

- Rolled out on `2026-03-14 03:49 UTC` to DB Check instance `inst-783131dc` (`https://dbcheck1771548489.baseliner.online`)
- UI deployment:
  - namespace `baseliner-dbcheck1771548489`
  - deployment `baseliner-dbcheck1771548489-ui`
  - image `baseliner-ui:release-bed40cd6-20260314034730`
  - revision `34`
  - rollout status `success`
- Control-plane state:
  - instance sync status `synced`
  - `lastSyncAt: 2026-03-14T03:49:16Z`
  - recent event: `Manual sync requested (Deploy device pages UI refinements to DB Check)`
- Live asset checks:
  - root serves `/assets/index-XyrN-rv2.js`
  - devices route chunk `/assets/DevicesPage-CTmQwEQ1.js` returned `200`
  - device-detail route chunk `/assets/DeviceDetailPage-BcdZb9t6.js` returned `200`
- Live string smoke:
  - Devices bundle includes `Explain device signals`
  - Device detail bundle includes `Current state`
  - Device detail bundle includes `No per-policy results were reported by the latest run`

## Notes

- The main risk is turning a slight refactor into a page rewrite. The approved direction is to remove duplicated summaries first, then tighten hierarchy.
- The second risk is making signal shapes clever instead of obvious. Favor utilitarian operator icons over novelty.
