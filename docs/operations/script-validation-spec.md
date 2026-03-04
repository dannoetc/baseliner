# Script Validation Spec (Control Plane v1)

This spec defines how Baseliner operators curate and validate script library entries before broad assignment use.

## Objective

Confirm each script is safe, contract-compliant, and operationally usable with auditable evidence.

## Scope (v1)

- Script language: PowerShell (`.ps1`)
- Validation target: script catalog entries (global curated set)
- Decision scope: script-specific, version-aware

## Status model

- `pending`: not validated yet
- `in_testing`: currently under local/tenant validation
- `validated`: approved for publish/assignment use
- `rejected`: failed validation, blocked from rollout
- `revoked`: previously validated but withdrawn after regression/risk

## Required validation gates

1. Catalog schema gate
- Entry IDs unique
- Required metadata present
- Enums constrained (`risk`, `support tier`, `default mode`)

2. Static script gate
- Script file exists at catalog path
- Required contract tokens present (`Mode`, `WhatIfOnly`, JSON output keys)
- PowerShell parser check succeeds

3. Runtime contract gate
- Detect run executes with deterministic JSON output
- Output includes required keys:
  - `script_id`
  - `script_version`
  - `started_at`
  - `finished_at`
  - `mode`
  - `what_if`
  - `compliant`
  - `changed`
  - `outcome`
  - `summary`
  - `evidence`
  - `errors`
- Exit code in allowed set: `0`, `1`, `2`

4. Local validation ledger gate
- Validation artifacts captured under `.artifacts/script-validation/`
- Script marked validated only after operator review

## Local framework (v1)

Tool path:

- `tools/script-validator`

Primary commands:

```bash
baseliner-script-validator lint-catalog --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml
baseliner-script-validator lint-scripts --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml
baseliner-script-validator validate-contract --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml --script-id BLR-CMP-001
baseliner-script-validator status --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml
baseliner-script-validator mark-validated --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml --script-id BLR-CMP-001 --notes "Validated on baseline host"
```

Optional publish flow:

```bash
baseliner-script-validator publish \
  --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml \
  --script-id BLR-CMP-001 \
  --cp-base-url https://<instance>/api \
  --cp-admin-key <ADMIN_KEY> \
  --tenant-id <TENANT_ID>
```

## Evidence and tracking artifacts

- Ledger: `.artifacts/script-validation/ledger.json`
- Per-run artifact: `.artifacts/script-validation/runs/<run-id>.json`
- Latest summary: `.artifacts/script-validation/latest-summary.json`

## Decision policy (v1 default)

Mark script `validated` only when:

- Static + runtime contract gates pass
- Local review confirms behavior and safety for category/risk level
- Notes document environment and any caveats

Mark script `rejected` when:

- Contract fails, runtime errors persist, or risk is unacceptable

Mark script `revoked` when:

- New regressions are found after previous validation

## Phase 1 catalog

Canonical source:

- `tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml`

Catalog details and the full 30-script listing are documented in:

- `docs/operations/script-validation-catalog-phase1.md`
