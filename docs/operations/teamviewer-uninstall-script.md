# TeamViewer Uninstall Script (PowerShell 5.1)

This document tracks a Baseliner-friendly TeamViewer uninstall script intended for script-library parity work
(pre-install, post-install, and uninstall script support).

## Script location

- `tools/software-validator/scripts/Uninstall-TeamViewer.ps1`

## Compatibility

- Windows PowerShell `5.1` compatible
- non-interactive execution supported (`-NoProfile -ExecutionPolicy Bypass`)

## Behavior

1. Detect TeamViewer install state (registry + `winget list`).
2. Stop TeamViewer runtime (`TeamViewer` service/processes).
3. Attempt silent winget uninstall:
   - `winget uninstall --id TeamViewer.TeamViewer --exact --silent --disable-interactivity --source winget`
4. If still installed, attempt registry/MSI uninstall fallback.
5. Emit JSON summary to stdout and return:
   - `0` for `already_absent` or `uninstalled`
   - `1` for `failed_still_installed`

## Test evidence (local workstation)

Date (UTC): `2026-02-27T00:21:29Z`

Command:

```powershell
C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\software-validator\scripts\Uninstall-TeamViewer.ps1
```

Result:

- `outcome`: `uninstalled`
- `winget_uninstall.exit_code`: `0`
- artifact: `C:\ProgramData\Baseliner\validation-runs\teamviewer-uninstall-script-test-20260227-elevated.json`

Post-check:

- `winget list --id TeamViewer.TeamViewer --exact` => no installed package found
- TeamViewer uninstall registry entries absent
- TeamViewer service absent

## Notes

- The script may fail with MSI `1603`/`1730` when not running in an elevated context.
- For production automation, run this script as SYSTEM or elevated Administrator.
