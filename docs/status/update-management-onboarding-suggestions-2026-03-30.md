# Update Management Onboarding Suggestions

Date: `2026-03-30`
Owner: `codex`
Status: `live_verified`

## Trigger

- The next `Phase 2b` step after coverage framing was to stop showing `Ad hoc` applications as a dead-end label and start suggesting the actual ownership path.

## What Changed

- `ui/src/components/admin/OperationsPanel.tsx` now renders an `Onboarding suggestions` block whenever the current grouped application set includes `Ad hoc` rows.
- Each suggestion explains:
  - which application is still unmanaged
  - why it is a candidate for onboarding now
  - the recommended Software Library path
- The block also includes a direct `Open Software Library` handoff so operators can start the onboarding flow without leaving the context mentally.

## Verification

- `cd /opt/baseliner/ui && npx vitest run src/components/admin/OperationsPanel.test.tsx --reporter=basic`
- `cd /opt/baseliner/ui && npm run build`
- DB Check rollout from clean-tree commit `60841fda`
- k8s rollout success for:
  - `baseliner-dbcheck1771548489-api`
  - `baseliner-dbcheck1771548489-ui`
- live browser validation on `https://dbcheck1771548489.baseliner.online/ops/operations`
  - tenant `b1002faf-9dae-4f94-a233-e9d51224d0aa`
  - live screenshot: `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-30-onboarding/ops-operations-live-onboarding.png`
  - live summary: `/opt/baseliner/.artifacts/ui-audit-live/update-management-2026-03-30-onboarding/ops-operations-live-onboarding-summary.txt`

## Next Step

- Decide whether the next follow-up should add stronger coverage metrics or suggestion priority rules based on recurrence across scans/devices.
