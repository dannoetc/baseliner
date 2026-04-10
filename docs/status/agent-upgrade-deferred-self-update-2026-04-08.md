# Agent Upgrade Deferred Self-Update

- Date: `2026-04-08`
- Scope: `Windows service-hosted agent self-update`
- Status: `follow-up_required`

## Trigger

- DB Check rollout to `0.19.2` kept failing on `DESKTOP-B0L3E30` even after the feed and tenant release metadata were corrected.

## Live Findings

- Failed rollout commands:
  - `891af817-70e3-469c-9b67-debe2cbcc696`
  - `2aa031fd-f5d0-470c-bc95-20b91580124d`
- Both launched the updater, ran for about three minutes, and ended with `agent_update exit_code=1`.
- Live diagnostic command `2aa7dced-4339-4039-860c-e3da99edc638` confirmed:
  - `BaselinerAgent` service still `Running`
  - installed binary still old (`0.18.3` host, `LastWriteUtc 2026-03-15T21:41:28Z`)
  - recent logs:
    - `update-20260408-095448.log` (`61802` bytes)
    - `installer-20260408-095723.log` (`1924` bytes)

## Interpretation

- The updater was trying to run the installer inline from the same service-hosted agent execution path that initiated the command.
- That leaves the old service image effectively in use while the installer attempts an in-place payload swap under `C:\Program Files\Baseliner`.
- The tiny installer transcript plus unchanged installed binary strongly indicate an early self-update failure before the payload replacement could complete.

## Change

- `scripts/agent/Update-BaselinerAgent.ps1`
  - add deferred upgrade path for upgrade-mode runs when `BaselinerAgent` already exists
  - stage a helper PowerShell script in the update work dir
  - launch a one-shot SYSTEM scheduled task to execute the installer after the updater exits
  - emit deferred helper transcript path `C:\ProgramData\Baseliner\logs\deferred-update-<timestamp>.log`
  - keep inline installer execution as fallback if task scheduling fails
- `agent/tests/test_packaging_scripts.py`
  - assert the deferred service-update logic is present
- `agent/packaging/README.md`
  - document deferred service-hosted upgrades

## Verification

- `PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_packaging_scripts.py`

## Follow-up

- Operator validation after the first deferred-update republish showed the scheduled task could remain `Queued` instead of launching the helper immediately.
- Operator validation also showed the helper script was not appearing under `C:\Windows\Temp`, so the task launch was still coupled to temp-root staging.
- The original `0.18.3`/`0.19.1` updater path did not use a deferred scheduled task at all; it invoked the installer inline.
- The updater has now been changed to stage the payload and deferred helper under `C:\ProgramData\Baseliner\updates\<timestamp>` so the scheduled task no longer depends on `%TEMP%`.
- The next debugging step is to republish this staging-path fix, then capture the created task definition and last-run result from the endpoint if launch still fails.

## Remaining Step

- Republish the updated `0.19.2` updater script to the public feed and refresh the tenant release hash so DB Check rollout commands pick up the deferred self-update path.
