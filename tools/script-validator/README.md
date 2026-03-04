# Baseliner Script Validator

Local CLI for curating, testing, tracking, and optionally publishing Baseliner Script Library items.

## Install

```bash
cd tools/script-validator
python -m pip install -e .
```

## Commands

### `generate_phase1_scripts.ps1`

Generate or refresh the phase-1 script scaffolds from catalog entries.

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File tools/script-validator/scripts/generate_phase1_scripts.ps1
```

### `lint-catalog`

Validate catalog schema, IDs, enums, and required fields.

```bash
baseliner-script-validator lint-catalog \
  --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml
```

### `lint-scripts`

Checks script files exist, enforce contract tokens, and attempts PowerShell parse validation.

```bash
baseliner-script-validator lint-scripts \
  --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml
```

### `validate-contract`

Executes one script and validates output contract.

```bash
baseliner-script-validator validate-contract \
  --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml \
  --script-id BLR-CMP-001
```

Optional:

- `--mode Detect|Apply` (default `Detect`)
- `--no-what-if` (default runs with `-WhatIfOnly`)
- `--timeout-seconds 300`
- `--engine auto|powershell|pwsh`

### `validate-catalog`

Runs contract checks for catalog scripts (filterable by category/risk).

```bash
baseliner-script-validator validate-catalog \
  --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml \
  --only-category compliance
```

### `status`

Shows local validation tracking status from ledger.

```bash
baseliner-script-validator status \
  --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml
```

### `mark-validated`

Marks a script validated in local ledger after review.

```bash
baseliner-script-validator mark-validated \
  --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml \
  --script-id BLR-CMP-001 \
  --notes "Tiered checks passed on baseline test host"
```

### `publish`

Optional push to Baseliner script library APIs (global scope by default).

```bash
baseliner-script-validator publish \
  --catalog-path tools/script-validator/catalogs/phase1-msp-script-library-v1.yaml \
  --script-id BLR-CMP-001 \
  --cp-base-url https://example.baseliner.online \
  --cp-admin-key <ADMIN_KEY>
```

For dry-run:

```bash
baseliner-script-validator publish ... --dry-run
```

## Local Tracking Artifacts

- `.artifacts/script-validation/ledger.json`
- `.artifacts/script-validation/runs/<run-id>.json`
- `.artifacts/script-validation/latest-summary.json`
