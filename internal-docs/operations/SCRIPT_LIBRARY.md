# Script Library (GLOBAL → LOCAL)

Scripts are now versioned with immutable published revisions.

## Scope model

- **GLOBAL**: curated read-only templates.
- **LOCAL**: tenant-editable scripts, including clones from global.

## Clone workflow

1. Create/seed a GLOBAL script.
2. Use **Clone to Local** to create a LOCAL script with origin pointers.
3. Edit by creating new draft versions.
4. Publish draft to create immutable evidence-bound version.

## Versioning

- Every version has SHA256 (`content_sha256`).
- Published versions are immutable.
- Rollback is done by `set-latest` to a prior published version.

## Rebase

LOCAL clones can rebase from upstream GLOBAL latest.
Rebase creates a new LOCAL draft; no auto-merge is performed.

## Where used / deletion safety

- Use `GET /api/v1/admin/script-library/{script_id}/where-used`.
- Delete is blocked when policy references exist.

## Policy guidance

- Policies may reference GLOBAL and LOCAL scripts.
- Prefer LOCAL pinned versions for production customization.

## Evidence/provenance

Policy script refs now carry SHA and may include `script_version_id`.
Run/evidence payloads preserve referenced script identity and hash for audit traceability.
