# Agent Release SHA Mismatch - 2026-04-02

- Tenant: `b1002faf-9dae-4f94-a233-e9d51224d0aa`
- Release: `0.19.1`
- Active release row: `96c3269d-a091-488b-80ee-b9033c6a3580`
- Device affected during validation: `1a043866-3c79-4bd7-9a80-641ee4e52a0b`

## What happened

- The public `0.19.1` feed was refreshed to serve the fixed `Update-BaselinerAgent.ps1`.
- The tenant-scoped active release metadata was not refreshed at the same time.
- New rollout-generated `agent_update` commands therefore continued embedding the old checksum and failed with:
  - `agent_update payload sha256 mismatch after download`

## Verified mismatch

- Public feed hash:
  - `1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`
- Tenant release metadata before fix:
  - `sha256 = 338a7148209f1f66e5b4a9beb2e01e31295c3cbaf47070094d55cf83c7862aaa`
  - `size_bytes = 11001`
- Failed commands on `DESKTOP-B0L3E30` all carried the old checksum:
  - `9f8adecb-06b0-4fc0-b1d5-799832dbc10b`
  - `d9788636-d867-483c-afb2-3921fe15c620`
  - `2012739e-7420-436f-8553-85b0801ed4a4`

## Fix

- Patched the active tenant release row in DB Check so it now stores:
  - `sha256 = 1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`
  - `size_bytes = 11125`
- Confirmed the active row and the public feed now match.

## Operator note

- The already-failed commands were created before the metadata fix and still contain the old checksum.
- A fresh agent update or rollout attempt is required so the device receives a new `agent_update` command built from the corrected release metadata.

## Recovery action

- Triggered a fresh rollout after the metadata fix:
  - rollout `4b5d8d20-cecf-4b49-97f5-87fa35a5c141`
  - device `1a043866-3c79-4bd7-9a80-641ee4e52a0b`
- Verified the new leased command:
  - command `2ec7a369-7677-4b5e-9948-a80ddd1783fa`
  - `payload.sha256 = 1b49f32e4becf3b081b65721a6aac8f655ae553f4073686aba5c8b7e413ab417`
  - status at verification time: `leased` / installer launching
