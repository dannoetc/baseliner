# Update Command Output Normalization

Date: `2026-04-10`
Owner: `codex`
Scope: `update command logs / winget spinner cleanup`

## Summary

Cleaned update-command `stdout`, `stderr`, and failure tails so winget spinner/progress animation no longer dominates operator-visible evidence.

The investigation started from DB Check device command `3323f813-6965-4037-ad3e-8e999c4562c2`, where both `device_commands.error` and `device_command_events.data.error` contained repeated `|`, `/`, `-`, and `\` frames after a winget timeout.

## Changes

- Agent:
  - normalized update-command PowerShell output before storing aggregate scan/install `stdout` and `stderr`
  - stripped spinner-only lines from timeout failure tails
- Server:
  - sanitized update-command output JSON, plain-text errors, and structured event data on ingest/read paths
  - ensured update history summaries do not echo spinner frames
- UI:
  - added a modal fallback that removes spinner/progress noise from update command output panes for already-persisted rows

## Verification

- `PYTHONPATH=/opt/baseliner/agent/src /opt/baseliner/.venv/bin/pytest -q agent/tests/test_device_commands.py -k update_action_install_timeout`
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_device_commands.py -k sanitizes_update_spinner_output`
- `ENV=test PYTHONPATH=/opt/baseliner/server/src /opt/baseliner/.venv/bin/pytest -q server/tests/test_updates_api.py -k history_classifies_install_reboot_pending_and_failures`
- `cd ui && npm test -- CommandExecutionModal.test.tsx --run`
- `python3 -m py_compile agent/src/baseliner_agent/device_commands.py server/src/baseliner_server/services/updates.py server/src/baseliner_server/api/v1/device.py server/src/baseliner_server/api/v1/admin/devices.py`

## Notes

- The server/UI fallback means older noisy update commands render cleanly without any DB rewrite.
- Future update-command completions should now store cleaned evidence directly from the agent path.
