# Agent Update Evidence Preservation

- Date: `2026-04-02`
- Scope: `agent_update completion evidence + command modal readability`
- Status: `implemented_local`

## Trigger

- Operator reviewed failed DB Check command `bdef7703-136c-4c2d-9c95-1b4fafb15552`.
- The stored record showed `-SkipEnroll` in both payload and output, but the visible failure reason still looked like an enrollment-contract bug.

## Findings

- The DB row is truncated at exactly `65536` bytes.
- The stored output keeps the early update transcript line and download chatter but loses the end of the run.
- The modal was rendering raw JSON / CLIXML, so even preserved lines were hard to read quickly.

## Changes

- `agent/src/baseliner_agent/device_commands.py`
  - preserve `agent_update` transcript paths
  - preserve bounded head/tail excerpts for `stdout` and `stderr`
  - emit `stderr_tail`, `stdout_tail`, and truncation flags
- `ui/src/pages/logs/CommandExecutionModal.tsx`
  - add `Upgrade run` tab for `agent_update`
  - decode CLIXML into readable lines
  - surface failure tail, transcript path, install args, artifact details, and truncation warning
- `ui/src/pages/logs/CommandExecutionModal.module.css`
  - add evidence panel and truncation notice treatment

## Verification

- `PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_device_commands.py -k preserves_failure_tail`
- `cd /opt/baseliner/ui && npx vitest run src/pages/logs/__tests__/CommandExecutionModal.test.tsx --reporter=basic`

## Remaining Step

- Roll to DB Check and trigger a fresh agent upgrade to verify the live modal now preserves and renders the tail that previously fell off the record.
