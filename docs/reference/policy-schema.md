# Policy schema

Placeholder for policy schema docs.

## TODO

- Document the current JSON schema/versioning expectations.
- Document supported resource types.

## winget.package

Required keys:

- `package_id`: winget catalog identifier.
- `ensure`: `present` (default) or `absent`.

Optional script hooks (PowerShell, Windows only):

- `pre_install_script`: inline PowerShell to run before install/upgrade/uninstall.
- `post_install_script`: inline PowerShell to run after successful remediation.
- `pre_install_timeout_seconds` / `post_install_timeout_seconds`: per-script timeouts (seconds).
- `pre_install_ref` / `post_install_ref`: reference to a Script Library item (object with `id`, `kind`, `sha256`).

Notes:

- In audit mode scripts are skipped.
- Only one of `*_script` or `*_ref` may be set for each hook.
- When using refs, `sha256` must match the server-computed digest of the Script Library item body.
