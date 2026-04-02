# Remediation Playbook Step-1 Stall - 2026-03-31

- Component: `server remediation automation`
- Scope:
  - `server/src/baseliner_server/services/remediation_automation.py`
  - `server/tests/test_remediation_automation.py`
  - DB Check tenant remediation playbook runs

## Live finding

- DB Check remediation playbook runs were stalling on step 1 (`retry_run`) even though the device command completed successfully.
- Representative live run:
  - playbook run `73b7849f-06a2-49b7-b816-8721609dbb0a`
  - step command `0c4f1223-3701-4ecc-9572-66c3e4291687` -> `succeeded`
  - relevant apply run `341ea684-0c1b-4f76-beb0-967aa8efeee1`
    - started before the remediation step
    - ended after the remediation step started

## Root cause

- Retry reconciliation only looked for `apply` runs with `started_at >= step.started_at`.
- That excluded in-flight `apply` runs that were already running when the remediation step started, even if they completed later and represented the correct retry evidence.

## Fix

- Retry reconciliation now only considers completed `apply` runs whose lifecycle overlaps the remediation step:
  - completed runs only (`ended_at IS NOT NULL`)
  - and either started after the step began or ended after the step began

## Verification

- Local:
  - `ENV=test PYTHONPATH=/tmp/baseliner-playbook-fix/server/src /opt/baseliner/.venv/bin/pytest -q /tmp/baseliner-playbook-fix/server/tests/test_remediation_automation.py -k "retry_run_uses_apply_only_evidence or test_retry_run_accepts_apply_that_started_before_step_but_finished_after"` -> `2 passed`
- Release:
  - clean commit `43b9afc0`
  - DB Check release tags:
    - `baseliner-api:release-43b9afc0-20260331175756`
    - `baseliner-ui:release-43b9afc0-20260331175756`
  - control-plane sync:
    - instance `inst-783131dc`
    - `syncStatus = "synced"`
    - `lastSyncAt = 2026-03-31T18:00:37Z`
- Live:
  - remediation worker restarted on `release-43b9afc0-20260331175756`
  - previously stuck playbook run `73b7849f-06a2-49b7-b816-8721609dbb0a` advanced to:
    - `status = "succeeded"`
    - step 1 `retry_run` -> `status = "succeeded"`
    - `run_id = 341ea684-0c1b-4f76-beb0-967aa8efeee1`
    - `terminal_reason = "resource_recovered_after_retry"`

## Notes

- The control-plane sync still reports the pre-existing tenant feed warning:
  - `POST /api/v1/admin/feed/sync-now -> 500`
- That warning did not block the image rollout or live remediation verification.
