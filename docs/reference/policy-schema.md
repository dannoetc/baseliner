# Policy schema

Baseliner policies are JSON objects with a document that contains a `resources` array.

Top-level policy fields (admin API):

- `name` (string)
- `description` (string, optional)
- `schema_version` (string, default `"1.0"`)
- `is_active` (boolean)
- `document` (object)

The effective policy sent to devices includes:

- `document.resources` (list of resource objects)
- `mode` (`audit` or `enforce`)
- `effectivePolicyHash` (stable hash for caching)

## Resources

### winget.package

**Required**

- `type`: `"winget.package"`
- `id`: stable resource id (used for de-dupe/reporting)
- `package_id`: winget catalog id (e.g. `"Mozilla.Firefox"`)
- `ensure`: `"present"` (default) or `"absent"`

**Optional**

- `name` (display name)
- `allow_upgrade` / `allowUpgrade` (boolean)
- `min_version` / `minVersion` (string)
- `version` (pinned version string)
- `source` (e.g. `"winget"` or `"msstore"`)

**Script hooks (PowerShell, Windows only)**

- `pre_install_script` / `post_install_script`: inline PowerShell
- `pre_install_timeout_seconds` / `post_install_timeout_seconds`
- `pre_install_ref` / `post_install_ref`: Script Library reference
  (`{ "id": "<uuid>", "kind": "pre_install" | "post_install", "sha256": "<digest>" }`)

Notes:

- In audit mode, scripts are skipped.
- Only one of `*_script` or `*_ref` may be set per hook.
- When using refs, `sha256` must match the server-computed digest.

### script.powershell

**Required**

- `type`: `"script.powershell"`
- `id`: stable resource id
- `detect` (inline script) **or** `detect_path` (file path)

**Optional**

- `name`
- `ensure`: `"present"` (default) or `"absent"`
- `remediate` / `remediate_path`
- `timeout_seconds` (default for detect/remediate/validate)
- `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Script Library refs**

- `detect_ref` / `remediate_ref`: Script Library references
  (`{ "id": "<uuid>", "kind": "detect" | "install" | "uninstall", "sha256": "<digest>" }`)

The agent resolves `*_ref` fields on-demand using device auth and replaces them with inline scripts.

### software.library_item

Use a curated Software Library item instead of embedding concrete resources in every policy.
The server expands these during compilation.

**Required**

- `type`: `"software.library_item"`
- `id`: software library item UUID
- `ensure`: `"present"` (default) or `"absent"`

Expansion rules:

- Winget-backed items compile to `winget.package`.
- PowerShell-backed items compile to `script.powershell` with script refs.

## Example policy

```json
{
  "name": "baseliner-windows-core",
  "schema_version": "1.0",
  "is_active": true,
  "document": {
    "resources": [
      {
        "type": "winget.package",
        "id": "mozilla.firefox",
        "package_id": "Mozilla.Firefox",
        "ensure": "present"
      },
      {
        "type": "script.powershell",
        "id": "core.marker",
        "detect": "Test-Path 'C:\\\\ProgramData\\\\Baseliner\\\\mvp_marker.txt'",
        "remediate": "New-Item -ItemType File -Force -Path 'C:\\\\ProgramData\\\\Baseliner\\\\mvp_marker.txt'"
      }
    ]
  }
}
```
