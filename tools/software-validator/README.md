# Baseliner Software Validator

Local CLI for validating software versions against Baseliner control-plane validation records.

## Install

```bash
cd tools/software-validator
python -m pip install -e .
```

## Commands

### `validate-winget`

Runs install/detect validation for one explicit software item/version and posts evidence signals.

```bash
baseliner-software-validator validate-winget \
  --cp-base-url https://control.example/api \
  --cp-admin-key <CONTROL_ADMIN_KEY> \
  --item-id <software_item_uuid> \
  --version <version_string>
```

Optional:

- `--validation-profile winget-install-v1`
- `--correlation-id <id>`
- default behavior keeps software installed after run (safe for local workstation testing)
- `--keep-installed` (explicitly keep software installed; same as default)
- `--cleanup` (opt in to post-run uninstall cleanup)
- default behavior skips preclean uninstall (safe for interactive workstations)
- `--preclean` (opt in to initial uninstall before validation)
- `--skip-preclean` (explicitly skip initial uninstall; same as default)
- `--source winget` (override source)
- `--package-id Vendor.Product` (override package id)
- `--agent-driven --tenant-base-url <url> --tenant-admin-key <key> --tenant-id <uuid> --device-key <device_key>` (execute via Baseliner agent/API)
- `--clear-assignments` (optional for agent-driven runs)
- `--agent-timeout-seconds 900`

Evidence captured for each validation run:
- Winget install command + result details
- Winget detect output + parsed version
- Local install footprint (registry entry match, uninstall/display-icon probe path existence, install location executable signal)
- Validation summary recommendation with blockers

### `seed-catalog`

Creates/updates software library items from a formal catalog file.

```bash
baseliner-software-validator seed-catalog \
  --cp-base-url https://control.example/api \
  --cp-admin-key <CONTROL_ADMIN_KEY> \
  --catalog-path tools/software-validator/catalogs/phase1-smb-msp-v1.yaml \
  --dry-run
```

Behavior:

- verifies package IDs using `winget search --id <id> --exact`
- entries that fail ID checks are reported as `pending_id_fix`
- uses real display names for created library items

### `validate-catalog`

Runs validation across catalog entries (optionally filtered).

```bash
baseliner-software-validator validate-catalog \
  --cp-base-url https://control.example/api \
  --cp-admin-key <CONTROL_ADMIN_KEY> \
  --catalog-path tools/software-validator/catalogs/phase1-smb-msp-v1.yaml \
  --only-priority P0
```

Optional:

- `--only-priority P0|P1`
- `--only-category browser`
- `--dry-run`
- `--preclean` / `--cleanup`
- `--agent-driven` + tenant/device flags to run catalog entries through the agent

### `catalog-status`

Reports control-plane validation status/evidence coverage for catalog entries.

```bash
baseliner-software-validator catalog-status \
  --cp-base-url https://control.example/api \
  --cp-admin-key <CONTROL_ADMIN_KEY> \
  --catalog-path tools/software-validator/catalogs/phase1-smb-msp-v1.yaml
```

### `verify-receivers`

Checks tenant feed readiness and confirms the target item/version is visible after sync.

```bash
baseliner-software-validator verify-receivers \
  --item-id <software_item_uuid> \
  --version <version_string> \
  --tenant-base-url https://tenant-a.example \
  --tenant-admin-key <TENANT_ADMIN_KEY> \
  --tenant-base-url https://tenant-b.example \
  --tenant-admin-key <TENANT_ADMIN_KEY_B>
```

If one `--tenant-admin-key` is provided with many `--tenant-base-url` values, the key is reused for all.

### `recommend-publish`

Queries control-plane revision preflight and reports whether publish is blocked.

```bash
baseliner-software-validator recommend-publish \
  --cp-base-url https://control.example/api \
  --cp-admin-key <CONTROL_ADMIN_KEY> \
  --revision <feed_revision>
```
