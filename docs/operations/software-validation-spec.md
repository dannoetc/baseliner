# Software Validation Spec (Control Plane v1)

This spec defines how Baseliner operators validate GLOBAL software versions before publishing to stable feed channels.

## Objective

Confirm a software version is installable, detectable, and operationally safe enough to be curated in the GLOBAL catalog.

## Scope (v1)

- Package source: WinGet
- Validation target: control-plane software version (`item_id` + `version`)
- Decision scope: version-specific (not item-wide)

## Validation statuses

- `pending`: not yet started or missing required evidence
- `in_testing`: evidence collection in progress
- `validated`: approved for stable feed inclusion
- `rejected`: failed validation; do not publish
- `revoked`: previously validated, now withdrawn

## Required evidence signals

Each test run should emit at least the following signals to control-plane validation evidence:

1. `winget.install.command`
- command line used (sanitized)

2. `winget.install.result`
- `exit_code`
- `duration_ms`
- short `stdout_tail`
- short `stderr_tail`

3. `winget.detect.result`
- `detected` boolean
- `installed_version`
- `query_method` (`winget list`, registry, custom)

4. `system.reboot.required`
- `required` boolean
- source/mechanism of detection

5. `validation.summary`
- aggregate outcome and notes

Optional useful signals:

- `winget.uninstall.result`
- `windows.eventlog.installer_errors`
- `package.manifest.hash`
- `package.publisher`

## Evidence payload contract

POST to:

`/library/software/{item_id}/versions/{version}/validation/evidence`

Body:

```json
{
  "signalKey": "winget.install.result",
  "signalValue": {
    "exit_code": 0,
    "duration_ms": 41234,
    "stdout_tail": "...",
    "stderr_tail": ""
  },
  "signalLevel": "info",
  "source": "agent",
  "collectedAt": "2026-02-25T18:00:00Z"
}
```

Fields:

- `signalKey`: stable key name for the signal
- `signalValue`: JSON object or primitive
- `signalLevel`: `info` | `warn` | `fail`
- `source`: `manual` | `agent` | `ci`
- `collectedAt`: optional ISO timestamp

## Decision update contract

PUT to:

`/library/software/{item_id}/versions/{version}/validation`

Body:

```json
{
  "status": "validated",
  "validationProfile": "winget-install-v1",
  "decisionSummary": "Install/detect passed on baseline VM; no critical warnings.",
  "reason": "Promote to curated stable catalog"
}
```

## Decision policy (v1 default)

Mark `validated` only when:

- Install succeeds (`exit_code = 0`)
- Detect succeeds and version is confirmed
- No critical (`fail`) safety signals remain open

Mark `rejected` when:

- Install fails, detect fails, or high-risk evidence is present

Mark `revoked` when:

- A previously validated version later shows regression or risk

## Publish enforcement

- Stable feed publish is blocked if referenced software versions are not `validated`.
- Beta feed may still be used for pre-validation workflows.

## Audit requirements

Every decision transition and evidence submission must be auditable with:

- actor identity
- timestamp
- item/version identifiers
- rationale (`reason` / summary)

## Local tester (Codex workstation) handoff checklist

1. Resolve target `item_id` + `version` from control-plane catalog.
2. Set status to `in_testing`.
3. Execute install + detect tests.
4. Post required evidence signals.
5. Set final status (`validated` or `rejected`) with summary/rationale.
6. If future regression found, move to `revoked` and capture evidence.
