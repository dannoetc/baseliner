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

---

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

---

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

---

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

---

### windows.registry.value

Enforce the presence, absence, type, and data of a specific Windows registry value.

**Required**

- `type`: `"windows.registry.value"`
- `id`: stable resource id
- `hive`: registry hive (`HKLM`, `HKCU`, `HKCR`, `HKU`, `HKCC`). Also accepts full names
  (e.g. `HKEY_LOCAL_MACHINE`).
- `key_path`: registry key path relative to the hive (e.g. `SOFTWARE\Policies\Microsoft\Windows NT\DNSClient`)
- `value_name`: name of the registry value

**Optional**

- `ensure`: `"present"` (default) or `"absent"`
- `value_type`: `String` (default), `DWord`, `QWord`, `Binary`, `MultiString`, `ExpandString`
- `data`: desired value data. Type must match `value_type`. If omitted with `ensure: present`,
  only existence is checked.
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Notes**

- Legacy alias `registry.dword` is accepted and normalized to `windows.registry.value` with
  `value_type: DWord`.

---

### windows.registry.key

Enforce the presence or absence of a registry key (without managing individual values).

**Required**

- `type`: `"windows.registry.key"`
- `id`: stable resource id
- `hive`: registry hive (see `windows.registry.value`)
- `key_path`: registry key path relative to the hive

**Optional**

- `ensure`: `"present"` (default) or `"absent"`. `absent` removes the key and all subkeys.
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

---

### windows.service

Enforce the existence, startup type, and running state of a Windows service.

**Required**

- `type`: `"windows.service"`
- `id`: stable resource id
- `service_name`: Windows service name (e.g. `Spooler`)

**Optional**

- `ensure`: `"present"` (default) or `"absent"`
- `startup_type`: `automatic`, `manual`, `disabled`
- `state`: `running` or `stopped`. When `ensure: present` and `startup_type: disabled`,
  omitting `state` is recommended.
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Notes**

- `ensure: absent` stops and deletes the service.
- Startup type and state checks are independent; omit either to skip that check.

---

### windows.feature

Enforce the enabled or disabled state of a Windows optional feature (`Get-WindowsOptionalFeature`).

**Required**

- `type`: `"windows.feature"`
- `id`: stable resource id
- `feature_name`: Windows optional feature name (e.g. `TelnetClient`)

**Optional**

- `ensure`: `"present"` (maps to `Enabled`, default) or `"absent"` (maps to `Disabled`)
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Notes**

- Requires elevation. Feature changes may require a reboot; the agent does not force one.

---

### windows.local_user

Enforce the presence or absence of a local user account and optional group membership.

**Required**

- `type`: `"windows.local_user"`
- `id`: stable resource id
- `username`: local account name

**Optional**

- `ensure`: `"present"` (default) or `"absent"`
- `groups`: list of local group names the user must belong to (only checked when `ensure: present`)
- `password`: password to set on creation (plain text; only applied at creation, not rotation)
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

---

### windows.local_group

Enforce the presence or absence of a local group.

**Required**

- `type`: `"windows.local_group"`
- `id`: stable resource id
- `group_name`: local group name

**Optional**

- `ensure`: `"present"` (default) or `"absent"`
- `description`: group description (applied on creation or update)
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

---

### windows.local_group_member

Enforce the membership of a principal in a local group.

**Required**

- `type`: `"windows.local_group_member"`
- `id`: stable resource id
- `group_name`: local group name
- `member_name`: principal to add or remove (local account, domain account, or SID)

**Optional**

- `ensure`: `"present"` (default) or `"absent"`
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

---

### windows.firewall.rule

Enforce the presence, absence, or enabled/disabled state of a Windows Firewall rule by display name.

**Required**

- `type`: `"windows.firewall.rule"`
- `id`: stable resource id
- `rule_name`: firewall rule display name

**Optional**

- `ensure`: `"present"` (default) or `"absent"`
- `enabled`: boolean — enforce enabled (`true`) or disabled (`false`) state
- `action`: `Allow` or `Block`
- `direction`: `Inbound` or `Outbound`
- `profile`: `Domain`, `Private`, `Public`, or `Any`
- `protocol`: e.g. `TCP`, `UDP`
- `local_port`: e.g. `445`
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Notes**

- When `ensure: present` and the rule does not exist, the agent creates it with the supplied
  `direction`, `action`, `profile`, `protocol`, and `local_port` values.
- Detection only checks existence and `enabled` state; other attributes are not re-validated on
  subsequent runs.

---

### windows.firewall.profile

Enforce the enabled state of Windows Firewall for a profile (`Domain`, `Private`, `Public`,
or `any` to target all three).

**Required**

- `type`: `"windows.firewall.profile"`
- `id`: stable resource id
- `profile`: `domain`, `private`, `public`, or `any`

**Optional**

- `ensure`: `"present"` (default, maps to `enabled: true`) or `"absent"` (maps to `enabled: false`)
- `enabled`: boolean override — takes precedence over `ensure` for the enabled value
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

---

### windows.defender.preference

Enforce a specific Windows Defender preference setting via `Get-MpPreference` /
`Set-MpPreference`.

**Required**

- `type`: `"windows.defender.preference"`
- `id`: stable resource id
- `setting_name`: `Get-MpPreference` property name (e.g. `DisableRealtimeMonitoring`,
  `PUAProtection`, `CloudBlockLevel`)
- `value`: desired value (type must match the property)

**Optional**

- `ensure`: `"present"` (default) — `"absent"` is accepted but treated the same as `present`
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Notes**

- `value` comparison is string-based (`"$current" -eq "$($spec.value)"`) to handle numeric and
  enum coercion from PowerShell.
- Requires elevation.

---

### windows.bitlocker.volume

Enforce the BitLocker protection state and minimum encryption percentage on a volume.

**Required**

- `type`: `"windows.bitlocker.volume"`
- `id`: stable resource id
- `mount_point`: drive letter with colon (e.g. `C:`)

**Optional**

- `ensure`: `"present"` (maps to `protection_status: on`, default) or `"absent"` (maps to `off`)
- `protection_status`: `"on"` or `"off"` (overrides `ensure` derivation)
- `min_encryption_percentage`: integer — minimum required encryption percentage (0–100). The
  volume must be at or above this threshold to be compliant.
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Notes**

- Detection uses `Get-BitLockerVolume`. Enforcement calls `Enable-BitLocker` (to enable) or
  `Disable-BitLocker` / `Resume-BitLockerAutoUnlock` (to disable). Full encryption is not waited
  for; the agent enforces protection status (key protectors on), not completion of encryption.
- Requires elevation.

---

### windows.audit_policy

Enforce a Windows advanced audit policy subcategory setting via `auditpol`.

**Required**

- `type`: `"windows.audit_policy"`
- `id`: stable resource id
- `subcategory`: audit policy subcategory name as shown in `auditpol /list /subcategory:*`
  (e.g. `Logon`, `Account Lockout`, `Credential Validation`)
- `setting`: one of `success`, `failure`, `success_and_failure`, `no_auditing`

**Optional**

- `ensure`: `"present"` (default). `"absent"` is treated as `no_auditing`.
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Notes**

- Requires elevation and the `SeSecurityPrivilege` right.

---

### windows.user_rights_assignment

Enforce the membership of principals in a Windows User Rights Assignment policy right
(managed via `secedit`).

**Required**

- `type`: `"windows.user_rights_assignment"`
- `id`: stable resource id
- `right_name`: policy right constant (e.g. `SeDenyRemoteInteractiveLogonRight`,
  `SeBackupPrivilege`)
- `principals`: list of account names or SIDs to add (`ensure: present`) or remove (`ensure: absent`)

**Optional**

- `ensure`: `"present"` (adds the principals, default) or `"absent"` (removes them)
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Notes**

- Principals are normalized to SIDs for comparison to handle display-name / alias differences
  across domain and local configurations.
- Both SID format (`*S-1-5-...`) and named formats (`BUILTIN\Guests`, `NT AUTHORITY\SYSTEM`)
  are accepted.
- Requires elevation.

---

### windows.scheduled_task

Enforce the presence, absence, or enabled/disabled state of a Windows Scheduled Task.

**Required**

- `type`: `"windows.scheduled_task"`
- `id`: stable resource id
- `task_name`: scheduled task name (e.g. `USO_UxBroker`)

**Optional**

- `task_path`: task folder path (e.g. `\Microsoft\Windows\UpdateOrchestrator\`). Defaults to `\`
  (root). A trailing backslash is added automatically if omitted.
- `ensure`: `"present"` (default) or `"absent"`. `absent` unregisters the task.
- `enabled`: boolean — enforce enabled (`true`) or disabled (`false`) state. Omit to skip this
  check entirely.
- `name` (display name)
- `timeout_seconds`, `detect_timeout_seconds`, `remediate_timeout_seconds`, `validate_timeout_seconds`

**Notes**

- Task **creation** is not supported via this handler. If `ensure: present` and the task does not
  exist, the agent reports non-compliant and remediation exits with an error. Use
  `script.powershell` to create tasks from scratch.
- Common compliance use cases: disable telemetry tasks (`enabled: false`), remove unwanted
  scheduled tasks (`ensure: absent`), assert maintenance tasks exist and are enabled
  (`ensure: present`, `enabled: true`).

**Example — disable a telemetry task**

```json
{
  "type": "windows.scheduled_task",
  "id": "uso-ux-broker-disabled",
  "task_name": "USO_UxBroker",
  "task_path": "\\Microsoft\\Windows\\UpdateOrchestrator\\",
  "ensure": "present",
  "enabled": false
}
```

---

## Common timeout fields

Every resource type accepts these optional timeout overrides (all in seconds):

| Field | Default | Description |
|---|---|---|
| `timeout_seconds` | 120 | Default for all phases |
| `detect_timeout_seconds` | `timeout_seconds` | Detect phase only |
| `remediate_timeout_seconds` | `timeout_seconds` | Remediate phase only |
| `validate_timeout_seconds` | `timeout_seconds` | Validate phase only |

---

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
        "type": "windows.registry.value",
        "id": "disable-autorun",
        "hive": "HKLM",
        "key_path": "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\Explorer",
        "value_name": "NoDriveTypeAutoRun",
        "value_type": "DWord",
        "data": 255
      },
      {
        "type": "windows.firewall.profile",
        "id": "fw-domain-on",
        "profile": "domain",
        "enabled": true
      },
      {
        "type": "windows.audit_policy",
        "id": "audit-logon-success-failure",
        "subcategory": "Logon",
        "setting": "success_and_failure"
      },
      {
        "type": "windows.scheduled_task",
        "id": "uso-ux-broker-disabled",
        "task_name": "USO_UxBroker",
        "task_path": "\\Microsoft\\Windows\\UpdateOrchestrator\\",
        "ensure": "present",
        "enabled": false
      },
      {
        "type": "script.powershell",
        "id": "core.marker",
        "detect": "Test-Path 'C:\\ProgramData\\Baseliner\\mvp_marker.txt'",
        "remediate": "New-Item -ItemType File -Force -Path 'C:\\ProgramData\\Baseliner\\mvp_marker.txt'"
      }
    ]
  }
}
```
