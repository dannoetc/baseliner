# Update Management Coverage Metrics

Date: `2026-03-30`
Owner: `codex`
Status: `live_verified`

## Trigger

- Coverage framing and onboarding suggestions are now live on the routed operations surface.
- The next approved `Phase 2b` step is to make coverage itself more measurable before refining suggestion priority rules.

## Goal

- Help operators understand the governed footprint without reading the grouped applications table row by row.

## What Changed

- Added stronger coverage metrics to `ui/src/components/admin/OperationsPanel.tsx` ahead of the grouped applications table.
- The routed surface now quantifies:
  - governed share
  - library-backed but unenforced share
  - ad hoc exposure
  - loaded offer / device impact where it materially helps the operator
- Each metric now shows:
  - percentage of loaded applications
  - application count
  - supporting offer-row / device footprint

## Verification

- `cd /opt/baseliner/ui && npx vitest run src/components/admin/OperationsPanel.test.tsx --reporter=basic`
- `cd /opt/baseliner/ui && npm run build`
- DB Check rollout from clean-tree commit `3913baa7`
- release images:
  - `baseliner-api:release-3913baa7-20260330175045`
  - `baseliner-ui:release-3913baa7-20260330175045`
- k8s rollout success for:
  - `baseliner-dbcheck1771548489-api`
  - `baseliner-dbcheck1771548489-ui`
- control-plane `syncStatus: synced` at `2026-03-30T17:51:10Z`
- live browser validation on `https://dbcheck1771548489.baseliner.online/ops/operations`
  - tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`
  - live read:
    - `0%` policy managed (`0/7 apps`)
    - `100%` library backed (`7/7 apps`)
    - `0%` ad hoc exposure (`0/7 apps`)
  - live screenshot: `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-30-coverage-metrics/ops-operations-live-coverage-metrics.png`
  - live summary: `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-30-coverage-metrics/ops-operations-live-coverage-metrics-summary.txt`

## Next Step

- Improve suggestion priority rules so onboarding guidance can rank unmanaged applications more intelligently than the current grouped-table heuristic.
