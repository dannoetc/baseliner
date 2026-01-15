# Policy resolution

## Effective policy compilation (current)

Baseliner compiles a single policy document for each device using deterministic rules:

- **Assignment priority**: higher numeric `priority` wins.
- **Target tie-breaker**: device assignments win over group assignments at the same priority.
- **Recency tie-breaker**: `updated_at` desc (fallback to `created_at`), then assignment id desc.
- **Resource de-dupe**: “first wins” by resource key:
  - default key: `(type, id)`
  - for `winget.package`: de-dupe by winget catalog id when available (`package_id`/`packageId`)

## Mode semantics

The effective mode is:

- `audit` **only if** every included assignment is audit
- otherwise `enforce`

## Software library expansion

Resources of type `software.library_item` are expanded during compilation into concrete
resources (`winget.package` or `script.powershell`) so the agent only sees executable items.

## Metadata returned to devices

The device policy response includes:

- `effectivePolicyHash` — hash of the compiled policy (used for caching / “no-op” detection)
- `meta.sources` — the ordered list of contributing assignments (policy id/name, priority, target)
- `meta.compile` — merge metadata, conflicts, and expansion details (for diagnostics)
