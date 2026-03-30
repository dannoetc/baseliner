# Reports Optional Baseline Selection

Date: `2026-03-27`
Owner: `codex`
Status: `local_verified`

## Trigger

- Operator review flagged that Reports effectively required a baseline pack even in audit-mode workflows where no pack had been intentionally applied yet.

## Problem

- The Reports page auto-selected the first available baseline pack.
- That made ops and inventory reports feel baseline-gated even though the backend already supports those views without `baseline_pack_id`.
- Compliance posture and export creation requirements were implicit instead of explicit.

## Implementation Outcome

- `Baseline pack` is now optional until the operator deliberately chooses one.
- Ops and inventory reports continue to load with no selected pack.
- `Compliance Posture` now explains that a baseline pack is required for scorecards, posture trends, and waiver aging.
- `Exports` now:
  - keeps historical exports visible across packs
  - disables `Create export` until a baseline pack is selected
  - explains why creation is gated
- Preset application now clears stale baseline selection when the selected preset does not specify a pack.

## Files

- `ui/src/pages/ReportsPage.tsx`
- `ui/src/pages/ReportsPage.test.tsx`
- `ui/e2e/reports-center.visual.spec.ts`

## Verification Snapshot

- `cd /opt/baseliner/ui && npx vitest run src/pages/ReportsPage.test.tsx --reporter=basic`
  - Result: `pass`
- `cd /opt/baseliner/ui && npx playwright test e2e/reports-center.visual.spec.ts --config playwright.config.ts`
  - Result: `pass`
- `npm --prefix /opt/baseliner/ui run build`
  - Result: `pass`

## Notes

- This change is verified locally in the UI test harness and Playwright stubbed environment.
- No rollout has been performed yet in this task.
