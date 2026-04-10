# Agent Desktop App

The Windows agent ships with a user-session desktop companion, `baseliner-tray.exe`.

Current implementation note:
- The primary tray client is a native Rust/Win32 executable.
- Packaging can still fall back to the older `.NET` desktop client, or finally to the legacy Python tray, on hosts without the preferred toolchain.

## What it does

- Shows a tray icon with current device health.
- Opens a local status window backed by the agent service.
- Opens the local logs folder.
- Creates a support bundle for troubleshooting.
- Lets the signed-in user enable or disable tray autostart for their account.

## How it gets status

- Preferred path: the app queries the local agent service over `\\.\pipe\BaselinerAgent.Ui.v1`.
- Fallback path: if the broker is unavailable, the app falls back to local snapshot reads through `baseliner-agent.exe tray-status`.

This means the desktop app can still surface useful local state during service or broker issues, but broker-backed results are the source of truth when available.

## Startup behavior

- Installer-managed deployments register machine-wide startup for `baseliner-tray.exe`.
- The app also exposes a per-user `Start at Login` toggle for the current signed-in user.
- Service-side tray launch is disabled by default; the tray is expected to run in the user session.

## Logs and diagnostics

- Service and runtime logs: `C:\ProgramData\Baseliner\logs\`
- Tray fallback logs from older Python builds: `%LOCALAPPDATA%\Baseliner\logs\`
- Support bundles include redacted config, state, health, agent logs, recent run logs, and relevant diagnostics.

## What to verify during pilot testing

- Tray icon appears after sign-in.
- `Open Status` shows current health and enrollment state.
- `Create Support Bundle` produces a zip file and opens its location.
- `Open Logs Folder` lands in the expected local logs path.
- `Start at Login` changes the current-user startup setting without requiring elevation.
