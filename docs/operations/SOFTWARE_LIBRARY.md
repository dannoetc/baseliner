# Software Library (GLOBAL → LOCAL, versioned)

## Scopes
- **GLOBAL**: curated operator-managed templates; immutable in place.
- **LOCAL**: customer-local items (including clones) that can be edited via draft revisions.

## Versioning
- Each software item has immutable published versions in `software_library_versions`.
- Versions store:
  - `schema_version`
  - `definition_json`
  - `definition_sha256` (canonical JSON hash)
  - status (`draft` / `published`)
- `software_library_items.latest_published_version_id` selects the active published revision.

## Clone / Rebase workflow
- Clone GLOBAL → LOCAL creates a new LOCAL item and records:
  - `origin_item_id`
  - `origin_version_id`
- Rebase creates a new LOCAL draft from upstream GLOBAL latest content (no merge).

## Policy references
Policies can reference software library items using:
- `id` (software item id)
- optional `version_ref`:
  - `latest` (default)
  - pinned version UUID

Compilation resolves to a published software version and records:
- `software_item_id`
- `software_version_id`
- `definition_sha256`
- `scope`

## Evidence / provenance
Expanded resources carry resolved software provenance and agent evidence captures:
- software item id
- software version id
- definition hash
- scope

This enables deterministic audit and rollback.

## Deletion safety
- `where-used` enumerates policy references.
- delete is blocked when referenced.
- deprecate marks items for no-new-use posture.
