from __future__ import annotations

import json
from typing import Any

from baseliner_agent.engine import ItemResult
from baseliner_agent.powershell import PowerShellResult, run_ps
from baseliner_agent.reporting import truncate, utcnow_iso
from baseliner_agent.uninstall_hardening import build_uninstall_policy, execute_with_retry


def _parse_json_from_stdout(stdout: str) -> dict[str, Any] | None:
    text = (stdout or "").strip()
    if not text:
        return None
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in reversed(lines):
        if not (line.startswith("{") and line.endswith("}")):
            continue
        try:
            payload = json.loads(line)
        except Exception:
            continue
        if isinstance(payload, dict):
            return payload
    return None


def _ps_spec_document(spec: dict[str, Any]) -> str:
    return f"$spec = @'\n{json.dumps(spec, ensure_ascii=False)}\n'@ | ConvertFrom-Json -Depth 16\n"


def _run_ps_with_json(
    script: str, *, timeout_s: int
) -> tuple[PowerShellResult, dict[str, Any] | None]:
    result = run_ps(script, timeout_s=timeout_s)
    return result, _parse_json_from_stdout(result.stdout)


def _item(
    *,
    resource_type: str,
    resource_id: str,
    name: str,
    ordinal: int,
    started_at: str,
    changed: bool,
    status_detect: str,
    status_remediate: str,
    status_validate: str,
    compliant_before: bool | None,
    compliant_after: bool | None,
    evidence: dict[str, Any],
    error: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "resource_type": resource_type,
        "resource_id": resource_id,
        "name": name,
        "ordinal": ordinal,
        "changed": changed,
        "reboot_required": False,
        "status_detect": status_detect,
        "status_remediate": status_remediate,
        "status_validate": status_validate,
        "started_at": started_at,
        "ended_at": utcnow_iso(),
        "compliant_before": compliant_before,
        "compliant_after": compliant_after,
        "evidence": evidence,
    }
    if error:
        payload["error"] = error
    return payload


_USER_RIGHTS_PRINCIPAL_HELPERS = r"""
function Resolve-PrincipalCanonical([string]$principal) {
  if (-not $principal) { return $null }
  $raw = $principal.Trim()
  if (-not $raw) { return $null }
  $sidCandidate = $raw.TrimStart('*')
  try {
    $sidObj = New-Object System.Security.Principal.SecurityIdentifier($sidCandidate)
    return $sidObj.Value.ToLowerInvariant()
  } catch { }
  try {
    $acct = New-Object System.Security.Principal.NTAccount($raw)
    $sid = $acct.Translate([System.Security.Principal.SecurityIdentifier])
    if ($sid -and $sid.Value) {
      return $sid.Value.ToLowerInvariant()
    }
  } catch { }
  return $raw.ToLowerInvariant()
}

function Resolve-PrincipalInfValue([string]$principal) {
  if (-not $principal) { return $null }
  $raw = $principal.Trim()
  if (-not $raw) { return $null }
  $canonical = Resolve-PrincipalCanonical $raw
  if ($canonical -and $canonical -match '^s-\d-\d+-.+') {
    return "*$canonical"
  }
  if ($raw.StartsWith('*')) { return $raw }
  return $raw
}
"""


class _WindowsPowerShellResourceHandler:
    resource_type = ""

    def _timeouts(self, res: dict[str, Any]) -> tuple[int, int, int]:
        def _get(key: str, fallback: int) -> int:
            value = res.get(key)
            if value is None:
                return fallback
            try:
                parsed = int(value)
            except Exception:
                return fallback
            return parsed if parsed > 0 else fallback

        default_timeout = _get("timeout_seconds", 120)
        return (
            _get("detect_timeout_seconds", default_timeout),
            _get("remediate_timeout_seconds", default_timeout),
            _get("validate_timeout_seconds", default_timeout),
        )

    def _common_meta(self, res: dict[str, Any], *, default_name: str) -> tuple[str, str, str]:
        rid = str(res.get("id") or "").strip() or default_name
        name = str(res.get("name") or "").strip() or rid
        ensure = str(res.get("ensure") or "present").strip().lower()
        if ensure not in {"present", "absent"}:
            ensure = "present"
        return rid, name, ensure

    def _missing_required(
        self,
        *,
        rid: str,
        name: str,
        ordinal: int,
        started_at: str,
        missing_field: str,
    ) -> ItemResult:
        evidence = {
            "error": {"type": "invalid_resource", "message": f"missing field: {missing_field}"}
        }
        item = _item(
            resource_type=self.resource_type,
            resource_id=rid,
            name=name,
            ordinal=ordinal,
            started_at=started_at,
            changed=False,
            status_detect="fail",
            status_remediate="skipped",
            status_validate="skipped",
            compliant_before=None,
            compliant_after=None,
            evidence=evidence,
            error={
                "type": "invalid_resource",
                "message": f"{self.resource_type} missing {missing_field}",
            },
        )
        return ItemResult(item=item, logs=[], success=False)

    def _execute(
        self,
        *,
        resource: dict[str, Any],
        rid: str,
        name: str,
        ordinal: int,
        mode: str,
        detect_script: str,
        remediate_script: str,
        validate_script: str,
        detect_timeout_s: int,
        remediate_timeout_s: int,
        validate_timeout_s: int,
        base_evidence: dict[str, Any],
    ) -> ItemResult:
        started_at = utcnow_iso()

        detect_result, detect_json = _run_ps_with_json(detect_script, timeout_s=detect_timeout_s)
        status_detect = "ok" if detect_result.exit_code == 0 else "fail"
        compliant_before = detect_result.exit_code == 0
        evidence: dict[str, Any] = dict(base_evidence)
        evidence["detect"] = {
            "exit_code": detect_result.exit_code,
            "stdout": truncate(detect_result.stdout),
            "stderr": truncate(detect_result.stderr),
            "result": detect_json,
            "timeout_seconds": detect_timeout_s,
        }

        if detect_result.exit_code == 124:
            item = _item(
                resource_type=self.resource_type,
                resource_id=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                changed=False,
                status_detect="fail",
                status_remediate="skipped",
                status_validate="skipped",
                compliant_before=None,
                compliant_after=None,
                evidence=evidence,
                error={"type": "timeout", "message": "detect timed out"},
            )
            return ItemResult(item=item, logs=[], success=False)

        if compliant_before:
            item = _item(
                resource_type=self.resource_type,
                resource_id=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                changed=False,
                status_detect=status_detect,
                status_remediate="skipped",
                status_validate="skipped",
                compliant_before=True,
                compliant_after=True,
                evidence=evidence,
            )
            return ItemResult(item=item, logs=[], success=True)

        if str(mode or "").lower() != "enforce":
            item = _item(
                resource_type=self.resource_type,
                resource_id=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                changed=False,
                status_detect=status_detect,
                status_remediate="skipped",
                status_validate="skipped",
                compliant_before=False,
                compliant_after=None,
                evidence=evidence,
            )
            return ItemResult(item=item, logs=[], success=False)

        ensure = str(((base_evidence.get("meta") or {}).get("ensure") or "present")).strip().lower()
        if ensure not in {"present", "absent"}:
            ensure = "present"
        uninstall_policy = build_uninstall_policy(
            resource,
            fallback_timeout_seconds=remediate_timeout_s,
        )
        uninstall_exec = None
        if ensure == "absent":
            uninstall_exec = execute_with_retry(
                operation=lambda timeout_s: _run_ps_with_json(
                    remediate_script, timeout_s=timeout_s
                ),
                policy=uninstall_policy,
                get_exit_code=lambda r: int(r[0].exit_code),
                get_stdout=lambda r: r[0].stdout,
                get_stderr=lambda r: r[0].stderr,
                clean_output=truncate,
            )
            rem_result, rem_json = uninstall_exec.result
            evidence["uninstall_attempts"] = uninstall_exec.attempts
            evidence["uninstall_summary"] = {
                "attempts_total": len(uninstall_exec.attempts),
                "final_exit_code": uninstall_exec.final_exit_code,
                "final_classification": uninstall_exec.final_classification,
                "exhausted_retries": uninstall_exec.exhausted_retries,
                "timeout_seconds": uninstall_policy.timeout_seconds,
                "retry_max_attempts": uninstall_policy.max_attempts,
                "hardening_enabled": uninstall_policy.enabled,
            }
        else:
            rem_result, rem_json = _run_ps_with_json(
                remediate_script, timeout_s=remediate_timeout_s
            )
        status_remediate = "ok" if rem_result.exit_code == 0 else "fail"
        evidence["remediate"] = {
            "exit_code": rem_result.exit_code,
            "stdout": truncate(rem_result.stdout),
            "stderr": truncate(rem_result.stderr),
            "result": rem_json,
            "timeout_seconds": (
                uninstall_policy.timeout_seconds if ensure == "absent" else remediate_timeout_s
            ),
        }
        if rem_result.exit_code != 0:
            if (
                ensure == "absent"
                and uninstall_exec is not None
                and uninstall_exec.exhausted_retries
            ):
                error_type = "uninstall_retry_exhausted"
            else:
                error_type = "timeout" if rem_result.exit_code == 124 else "remediation_failed"
            item = _item(
                resource_type=self.resource_type,
                resource_id=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                changed=False,
                status_detect=status_detect,
                status_remediate=status_remediate,
                status_validate="skipped",
                compliant_before=False,
                compliant_after=None,
                evidence=evidence,
                error={"type": error_type, "message": "remediation failed"},
            )
            return ItemResult(item=item, logs=[], success=False)

        val_result, val_json = _run_ps_with_json(validate_script, timeout_s=validate_timeout_s)
        status_validate = "ok" if val_result.exit_code == 0 else "fail"
        compliant_after = val_result.exit_code == 0
        evidence["validate"] = {
            "exit_code": val_result.exit_code,
            "stdout": truncate(val_result.stdout),
            "stderr": truncate(val_result.stderr),
            "result": val_json,
            "timeout_seconds": validate_timeout_s,
        }
        error = None
        success = compliant_after
        if not compliant_after:
            error = {
                "type": "validation_failed",
                "message": "resource is still non-compliant after remediation",
            }
        item = _item(
            resource_type=self.resource_type,
            resource_id=rid,
            name=name,
            ordinal=ordinal,
            started_at=started_at,
            changed=True,
            status_detect=status_detect,
            status_remediate=status_remediate,
            status_validate=status_validate,
            compliant_before=False,
            compliant_after=compliant_after,
            evidence=evidence,
            error=error,
        )
        return ItemResult(item=item, logs=[], success=success)


class WindowsRegistryValueHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.registry.value"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-registry")
        started_at = utcnow_iso()
        hive = str(res.get("hive") or "").strip().upper()
        key_path = str(res.get("key_path") or "").strip()
        value_name = str(res.get("value_name") or "").strip()
        if not hive:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="hive",
            )
        if not key_path:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="key_path",
            )
        if not value_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="value_name",
            )

        value_type = str(res.get("value_type") or "String").strip()
        desired_data = res.get("data")
        spec = {
            "hive": hive,
            "key_path": key_path,
            "value_name": value_name,
            "ensure": ensure,
            "value_type": value_type,
            "data": desired_data,
        }

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$path = "$($spec.hive):\$($spec.key_path)"
$exists = $false
$current = $null
if (Test-Path -LiteralPath $path) {
  try {
    $prop = Get-ItemProperty -LiteralPath $path -Name $spec.value_name -ErrorAction Stop
    $exists = $true
    $current = $prop.$($spec.value_name)
  } catch {
    $exists = $false
  }
}
$compliant = $false
if ($spec.ensure -eq "absent") {
  $compliant = -not $exists
} else {
  if ($exists) {
    if ($null -eq $spec.data) {
      $compliant = $true
    } elseif ($spec.data -is [System.Array]) {
      $compliant = (@($current) -join "|") -eq (@($spec.data) -join "|")
    } else {
      $compliant = "$current" -eq "$($spec.data)"
    }
  }
}
$result = @{ path = $path; value_name = $spec.value_name; exists = $exists; current = $current; compliant = $compliant }
$result | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$path = "$($spec.hive):\$($spec.key_path)"
if ($spec.ensure -eq "absent") {
  if (Test-Path -LiteralPath $path) {
    Remove-ItemProperty -LiteralPath $path -Name $spec.value_name -ErrorAction SilentlyContinue
  }
  @{changed=$true; action="remove"} | ConvertTo-Json -Compress
  exit 0
}
if (-not (Test-Path -LiteralPath $path)) {
  New-Item -Path $path -Force | Out-Null
}
$existing = $null
try {
  $existing = Get-ItemProperty -LiteralPath $path -Name $spec.value_name -ErrorAction Stop
} catch {
  $existing = $null
}
if ($null -ne $existing) {
  Set-ItemProperty -LiteralPath $path -Name $spec.value_name -Value $spec.data -Force
} else {
  New-ItemProperty -LiteralPath $path -Name $spec.value_name -Value $spec.data -PropertyType $spec.value_type -Force | Out-Null
}
@{changed=$true; action="set"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsRegistryKeyHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.registry.key"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-registry-key")
        started_at = utcnow_iso()
        hive = str(res.get("hive") or "").strip().upper()
        key_path = str(res.get("key_path") or "").strip()
        if not hive:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="hive",
            )
        if not key_path:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="key_path",
            )
        spec = {"hive": hive, "key_path": key_path, "ensure": ensure}

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$path = "$($spec.hive):\$($spec.key_path)"
$exists = Test-Path -LiteralPath $path
$compliant = if ($spec.ensure -eq "present") { $exists } else { -not $exists }
@{ path=$path; exists=$exists; compliant=$compliant } | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$path = "$($spec.hive):\$($spec.key_path)"
if ($spec.ensure -eq "present") {
  if (-not (Test-Path -LiteralPath $path)) {
    New-Item -Path $path -Force | Out-Null
  }
  @{changed=$true; action="create_key"} | ConvertTo-Json -Compress
  exit 0
}
if (Test-Path -LiteralPath $path) {
  Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction SilentlyContinue
}
@{changed=$true; action="remove_key"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsServiceHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.service"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-service")
        started_at = utcnow_iso()
        service_name = str(res.get("service_name") or "").strip()
        if not service_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="service_name",
            )
        startup_type = str(res.get("startup_type") or "").strip().lower()
        desired_state = str(res.get("state") or "").strip().lower()
        spec = {
            "service_name": service_name,
            "ensure": ensure,
            "startup_type": startup_type,
            "state": desired_state,
        }

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$svc = Get-Service -Name $spec.service_name -ErrorAction SilentlyContinue
$exists = $null -ne $svc
$startMode = $null
if ($exists) {
  try {
    $cim = Get-CimInstance Win32_Service -Filter ("Name='{0}'" -f $spec.service_name) -ErrorAction Stop
    $startMode = $cim.StartMode
  } catch {
    $startMode = $null
  }
}
$reasons = @()
$compliant = $false
if ($spec.ensure -eq "absent") {
  $compliant = -not $exists
} else {
  if (-not $exists) {
    $reasons += "service_missing"
  } else {
    $compliant = $true
    if ($spec.state -eq "running" -and $svc.Status -ne "Running") {
      $compliant = $false
      $reasons += "state_not_running"
    }
    if ($spec.state -eq "stopped" -and $svc.Status -ne "Stopped") {
      $compliant = $false
      $reasons += "state_not_stopped"
    }
    if ($spec.startup_type) {
      $normalized = @{auto="Auto"; manual="Manual"; disabled="Disabled"}[$spec.startup_type]
      if ($normalized -and $startMode -and $startMode -ne $normalized) {
        $compliant = $false
        $reasons += "startup_type_mismatch"
      }
    }
  }
}
@{
  service_name = $spec.service_name
  exists = $exists
  status = if ($exists) { "$($svc.Status)" } else { $null }
  start_mode = $startMode
  reasons = $reasons
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$svc = Get-Service -Name $spec.service_name -ErrorAction SilentlyContinue
if ($spec.ensure -eq "absent") {
  if ($null -ne $svc) {
    try { Stop-Service -Name $spec.service_name -Force -ErrorAction SilentlyContinue } catch {}
    sc.exe delete $spec.service_name | Out-Null
  }
  @{changed=$true; action="absent"} | ConvertTo-Json -Compress
  exit 0
}
if ($null -eq $svc) {
  @{changed=$false; error="service_missing"} | ConvertTo-Json -Compress
  exit 2
}
if ($spec.startup_type) {
  $map = @{auto="Automatic"; manual="Manual"; disabled="Disabled"}
  $startup = $map[$spec.startup_type]
  if ($startup) { Set-Service -Name $spec.service_name -StartupType $startup -ErrorAction SilentlyContinue }
}
if ($spec.state -eq "running") {
  Start-Service -Name $spec.service_name -ErrorAction SilentlyContinue
}
if ($spec.state -eq "stopped") {
  Stop-Service -Name $spec.service_name -Force -ErrorAction SilentlyContinue
}
@{changed=$true; action="configured"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsFeatureHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.feature"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-feature")
        started_at = utcnow_iso()
        feature_name = str(res.get("feature_name") or "").strip()
        if not feature_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="feature_name",
            )
        spec = {"feature_name": feature_name, "ensure": ensure}

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$feature = Get-WindowsOptionalFeature -Online -FeatureName $spec.feature_name -ErrorAction SilentlyContinue
$exists = $null -ne $feature
$state = if ($exists) { "$($feature.State)" } else { $null }
$compliant = $false
if (-not $exists) {
  $compliant = $false
} elseif ($spec.ensure -eq "present") {
  $compliant = $state -eq "Enabled"
} else {
  $compliant = $state -eq "Disabled"
}
@{ feature_name=$spec.feature_name; exists=$exists; state=$state; compliant=$compliant } | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
if ($spec.ensure -eq "present") {
  Enable-WindowsOptionalFeature -Online -FeatureName $spec.feature_name -NoRestart -All -ErrorAction SilentlyContinue | Out-Null
  @{changed=$true; action="enable"} | ConvertTo-Json -Compress
  exit 0
}
Disable-WindowsOptionalFeature -Online -FeatureName $spec.feature_name -NoRestart -ErrorAction SilentlyContinue | Out-Null
@{changed=$true; action="disable"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsLocalUserHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.local_user"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-local-user")
        started_at = utcnow_iso()
        username = str(res.get("username") or "").strip()
        if not username:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="username",
            )
        groups_raw = res.get("groups")
        groups = [str(g).strip() for g in groups_raw] if isinstance(groups_raw, list) else []
        groups = [g for g in groups if g]
        password = res.get("password")
        spec = {"username": username, "ensure": ensure, "groups": groups, "password": password}

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$user = Get-LocalUser -Name $spec.username -ErrorAction SilentlyContinue
$exists = $null -ne $user
$missingGroups = @()
$compliant = $false
if ($spec.ensure -eq "absent") {
  $compliant = -not $exists
} else {
  if ($exists) {
    $compliant = $true
    foreach ($g in $spec.groups) {
      $members = Get-LocalGroupMember -Group $g -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name
      $found = $false
      foreach ($m in $members) {
        if ($m -eq $spec.username -or $m -like ("*\\" + $spec.username)) { $found = $true; break }
      }
      if (-not $found) {
        $compliant = $false
        $missingGroups += $g
      }
    }
  }
}
@{
  username = $spec.username
  exists = $exists
  enabled = if ($exists) { [bool]$user.Enabled } else { $null }
  missing_groups = $missingGroups
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$user = Get-LocalUser -Name $spec.username -ErrorAction SilentlyContinue
if ($spec.ensure -eq "absent") {
  if ($null -ne $user) {
    Remove-LocalUser -Name $spec.username -ErrorAction SilentlyContinue
  }
  @{changed=$true; action="remove_user"} | ConvertTo-Json -Compress
  exit 0
}
if ($null -eq $user) {
  if ($spec.password) {
    $secure = ConvertTo-SecureString -AsPlainText -Force -String $spec.password
    New-LocalUser -Name $spec.username -Password $secure -ErrorAction SilentlyContinue | Out-Null
  } else {
    New-LocalUser -Name $spec.username -NoPassword -ErrorAction SilentlyContinue | Out-Null
  }
}
foreach ($g in $spec.groups) {
  $members = Get-LocalGroupMember -Group $g -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name
  $found = $false
  foreach ($m in $members) {
    if ($m -eq $spec.username -or $m -like ("*\\" + $spec.username)) { $found = $true; break }
  }
  if (-not $found) {
    Add-LocalGroupMember -Group $g -Member $spec.username -ErrorAction SilentlyContinue
  }
}
@{changed=$true; action="ensure_user"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": {"username": username, "ensure": ensure, "groups": groups}},
        )


class WindowsLocalGroupHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.local_group"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-local-group")
        started_at = utcnow_iso()
        group_name = str(res.get("group_name") or "").strip()
        if not group_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="group_name",
            )
        description = str(res.get("description") or "").strip()
        spec = {"group_name": group_name, "description": description, "ensure": ensure}

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$group = Get-LocalGroup -Name $spec.group_name -ErrorAction SilentlyContinue
$exists = $null -ne $group
$compliant = $false
if ($spec.ensure -eq "absent") {
  $compliant = -not $exists
} else {
  $compliant = $exists
}
@{
  group_name = $spec.group_name
  exists = $exists
  description = if ($exists) { $group.Description } else { $null }
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$group = Get-LocalGroup -Name $spec.group_name -ErrorAction SilentlyContinue
if ($spec.ensure -eq "absent") {
  if ($null -ne $group) {
    Remove-LocalGroup -Name $spec.group_name -ErrorAction SilentlyContinue
  }
  @{changed=$true; action="remove_group"} | ConvertTo-Json -Compress
  exit 0
}
if ($null -eq $group) {
  if ($spec.description) {
    New-LocalGroup -Name $spec.group_name -Description $spec.description -ErrorAction SilentlyContinue | Out-Null
  } else {
    New-LocalGroup -Name $spec.group_name -ErrorAction SilentlyContinue | Out-Null
  }
} elseif ($spec.description) {
  Set-LocalGroup -Name $spec.group_name -Description $spec.description -ErrorAction SilentlyContinue
}
@{changed=$true; action="ensure_group"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsLocalGroupMemberHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.local_group_member"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-local-group-member")
        started_at = utcnow_iso()
        group_name = str(res.get("group_name") or "").strip()
        member_name = str(res.get("member_name") or "").strip()
        if not group_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="group_name",
            )
        if not member_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="member_name",
            )
        spec = {
            "group_name": group_name,
            "member_name": member_name,
            "ensure": ensure,
        }

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$members = Get-LocalGroupMember -Group $spec.group_name -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name
$present = $false
foreach ($m in $members) {
  if ($m -eq $spec.member_name -or $m -like ("*\\" + $spec.member_name)) { $present = $true; break }
}
$compliant = if ($spec.ensure -eq "present") { $present } else { -not $present }
@{
  group_name = $spec.group_name
  member_name = $spec.member_name
  present = $present
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$members = Get-LocalGroupMember -Group $spec.group_name -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name
$present = $false
foreach ($m in $members) {
  if ($m -eq $spec.member_name -or $m -like ("*\\" + $spec.member_name)) { $present = $true; break }
}
if ($spec.ensure -eq "present") {
  if (-not $present) {
    Add-LocalGroupMember -Group $spec.group_name -Member $spec.member_name -ErrorAction SilentlyContinue
  }
  @{changed=$true; action="add_member"} | ConvertTo-Json -Compress
  exit 0
}
if ($present) {
  Remove-LocalGroupMember -Group $spec.group_name -Member $spec.member_name -ErrorAction SilentlyContinue
}
@{changed=$true; action="remove_member"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsFirewallRuleHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.firewall.rule"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-firewall-rule")
        started_at = utcnow_iso()
        rule_name = str(res.get("rule_name") or "").strip()
        if not rule_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="rule_name",
            )
        enabled = res.get("enabled")
        action = str(res.get("action") or "").strip()
        direction = str(res.get("direction") or "").strip()
        profile = str(res.get("profile") or "").strip()
        protocol = str(res.get("protocol") or "").strip()
        local_port = str(res.get("local_port") or "").strip()
        spec = {
            "rule_name": rule_name,
            "ensure": ensure,
            "enabled": enabled,
            "action": action,
            "direction": direction,
            "profile": profile,
            "protocol": protocol,
            "local_port": local_port,
        }

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$rule = Get-NetFirewallRule -DisplayName $spec.rule_name -ErrorAction SilentlyContinue | Select-Object -First 1
$exists = $null -ne $rule
$compliant = $false
if ($spec.ensure -eq "absent") {
  $compliant = -not $exists
} else {
  $compliant = $exists
  if ($compliant -and $null -ne $spec.enabled) {
    $expected = if ([bool]$spec.enabled) { "True" } else { "False" }
    $compliant = ($rule.Enabled -eq $expected)
  }
}
@{
  rule_name = $spec.rule_name
  exists = $exists
  enabled = if ($exists) { $rule.Enabled } else { $null }
  direction = if ($exists) { $rule.Direction } else { $null }
  action = if ($exists) { $rule.Action } else { $null }
  profile = if ($exists) { $rule.Profile } else { $null }
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$rule = Get-NetFirewallRule -DisplayName $spec.rule_name -ErrorAction SilentlyContinue | Select-Object -First 1
if ($spec.ensure -eq "absent") {
  if ($null -ne $rule) {
    Remove-NetFirewallRule -DisplayName $spec.rule_name -ErrorAction SilentlyContinue | Out-Null
  }
  @{changed=$true; action="remove_rule"} | ConvertTo-Json -Compress
  exit 0
}
if ($null -eq $rule) {
  $params = @{
    DisplayName = $spec.rule_name
    Direction = if ($spec.direction) { $spec.direction } else { "Inbound" }
    Action = if ($spec.action) { $spec.action } else { "Allow" }
    Enabled = if ($null -ne $spec.enabled -and -not [bool]$spec.enabled) { "False" } else { "True" }
  }
  if ($spec.profile) { $params["Profile"] = $spec.profile }
  if ($spec.protocol) { $params["Protocol"] = $spec.protocol }
  if ($spec.local_port) { $params["LocalPort"] = $spec.local_port }
  New-NetFirewallRule @params -ErrorAction SilentlyContinue | Out-Null
} else {
  $setParams = @{ DisplayName = $spec.rule_name }
  if ($spec.direction) { $setParams["Direction"] = $spec.direction }
  if ($spec.action) { $setParams["Action"] = $spec.action }
  if ($spec.profile) { $setParams["Profile"] = $spec.profile }
  if ($null -ne $spec.enabled) {
    $setParams["Enabled"] = if ([bool]$spec.enabled) { "True" } else { "False" }
  }
  Set-NetFirewallRule @setParams -ErrorAction SilentlyContinue | Out-Null
}
@{changed=$true; action="ensure_rule"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsDefenderPreferenceHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.defender.preference"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-defender-pref")
        started_at = utcnow_iso()
        setting_name = str(res.get("setting_name") or "").strip()
        if not setting_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="setting_name",
            )
        if "value" not in res:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="value",
            )
        spec = {
            "setting_name": setting_name,
            "ensure": ensure,
            "value": res.get("value"),
        }

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$prefs = Get-MpPreference
$name = $spec.setting_name
$current = $prefs.$name
$desired = $spec.value
$compliant = $false
if ($spec.ensure -eq "absent") {
  if ($null -eq $current) {
    $compliant = $true
  } elseif ($current -is [System.Array]) {
    $compliant = @($current).Count -eq 0
  } else {
    $compliant = "$current" -eq ""
  }
} else {
  if ($null -eq $desired) {
    $compliant = ($null -eq $current)
  } elseif ($desired -is [System.Array]) {
    $compliant = (@($current) -join "|") -eq (@($desired) -join "|")
  } else {
    $compliant = "$current" -eq "$desired"
  }
}
@{
  setting_name = $name
  current = $current
  desired = $desired
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$name = $spec.setting_name
$params = @{}
$params[$name] = $spec.value
if ($spec.ensure -eq "absent") {
  Remove-MpPreference @params -ErrorAction SilentlyContinue | Out-Null
  @{changed=$true; action="remove_preference"} | ConvertTo-Json -Compress
  exit 0
}
Set-MpPreference @params -ErrorAction SilentlyContinue
@{changed=$true; action="set_preference"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsBitLockerVolumeHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.bitlocker.volume"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-bitlocker-volume")
        started_at = utcnow_iso()
        mount_point = str(res.get("mount_point") or "").strip()
        if not mount_point:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="mount_point",
            )
        desired_protection = str(res.get("protection_status") or "").strip().lower()
        if desired_protection not in {"on", "off"}:
            desired_protection = "on" if ensure == "present" else "off"
        min_encryption = res.get("min_encryption_percentage")
        spec = {
            "mount_point": mount_point,
            "ensure": ensure,
            "protection_status": desired_protection,
            "min_encryption_percentage": min_encryption,
        }

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$vol = Get-BitLockerVolume -MountPoint $spec.mount_point -ErrorAction SilentlyContinue
$exists = $null -ne $vol
$protection = if ($exists) { "$($vol.ProtectionStatus)" } else { $null }  # On|Off
$encPct = if ($exists) { [int]$vol.EncryptionPercentage } else { 0 }
$compliant = $false
if (-not $exists) {
  $compliant = $false
} else {
  $wantOn = ($spec.protection_status -eq "on")
  $isOn = ($protection -eq "On")
  if ($wantOn) {
    $compliant = $isOn
  } else {
    $compliant = -not $isOn
  }
  if ($compliant -and $spec.min_encryption_percentage -ne $null) {
    $compliant = ($encPct -ge [int]$spec.min_encryption_percentage)
  }
}
@{
  mount_point = $spec.mount_point
  exists = $exists
  protection_status = $protection
  encryption_percentage = $encPct
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$vol = Get-BitLockerVolume -MountPoint $spec.mount_point -ErrorAction SilentlyContinue
if ($null -eq $vol) {
  @{changed=$false; error="volume_not_found"} | ConvertTo-Json -Compress
  exit 2
}
if ($spec.protection_status -eq "on") {
  if ("$($vol.ProtectionStatus)" -ne "On") {
    Enable-BitLocker -MountPoint $spec.mount_point -RecoveryPasswordProtector -UsedSpaceOnly -SkipHardwareTest -ErrorAction SilentlyContinue | Out-Null
  }
  @{changed=$true; action="enable_protection"} | ConvertTo-Json -Compress
  exit 0
}
if ("$($vol.ProtectionStatus)" -eq "On") {
  Disable-BitLocker -MountPoint $spec.mount_point -ErrorAction SilentlyContinue | Out-Null
}
@{changed=$true; action="disable_protection"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsAuditPolicyHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.audit_policy"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-audit-policy")
        started_at = utcnow_iso()
        subcategory = str(res.get("subcategory") or "").strip()
        setting = str(res.get("setting") or "").strip().lower()
        if not subcategory:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="subcategory",
            )
        if setting not in {"success", "failure", "success_and_failure", "no_auditing"}:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="setting",
            )
        if ensure == "absent":
            setting = "no_auditing"
        spec = {
            "subcategory": subcategory,
            "setting": setting,
            "ensure": ensure,
        }

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$raw = & auditpol /get /subcategory:"$($spec.subcategory)"
$exit = $LASTEXITCODE
$joined = ($raw -join "`n")
$normalized = $joined.ToLowerInvariant()
$current = "unknown"
if ($normalized -match "success and failure") { $current = "success_and_failure" }
elseif ($normalized -match "success") { $current = "success" }
elseif ($normalized -match "failure") { $current = "failure" }
elseif ($normalized -match "no auditing") { $current = "no_auditing" }
$compliant = ($exit -eq 0 -and $current -eq $spec.setting)
@{
  subcategory = $spec.subcategory
  desired = $spec.setting
  current = $current
  command_exit_code = $exit
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$succ = "disable"
$fail = "disable"
switch ($spec.setting) {
  "success" { $succ = "enable"; $fail = "disable" }
  "failure" { $succ = "disable"; $fail = "enable" }
  "success_and_failure" { $succ = "enable"; $fail = "enable" }
  "no_auditing" { $succ = "disable"; $fail = "disable" }
}
& auditpol /set /subcategory:"$($spec.subcategory)" /success:$succ /failure:$fail | Out-Null
$exit = $LASTEXITCODE
@{ changed = ($exit -eq 0); command_exit_code = $exit } | ConvertTo-Json -Compress
if ($exit -eq 0) { exit 0 } else { exit $exit }
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsFirewallProfileHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.firewall.profile"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-firewall-profile")
        started_at = utcnow_iso()
        profile = str(res.get("profile") or "").strip().lower()
        if profile not in {"domain", "private", "public", "any"}:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="profile",
            )
        enabled_value = res.get("enabled")
        if isinstance(enabled_value, bool):
            desired_enabled = enabled_value
        else:
            desired_enabled = ensure == "present"
        spec = {
            "profile": profile,
            "ensure": ensure,
            "enabled": bool(desired_enabled),
        }

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$targets = @()
if ($spec.profile -eq "any") { $targets = @("Domain", "Private", "Public") }
elseif ($spec.profile -eq "domain") { $targets = @("Domain") }
elseif ($spec.profile -eq "private") { $targets = @("Private") }
else { $targets = @("Public") }
$profiles = Get-NetFirewallProfile -ErrorAction SilentlyContinue | Where-Object { $targets -contains $_.Name }
$enabled = @{}
$compliant = $true
foreach ($p in $profiles) {
  $curr = [bool]$p.Enabled
  $enabled[$p.Name] = $curr
  if ($curr -ne [bool]$spec.enabled) {
    $compliant = $false
  }
}
@{
  profile = $spec.profile
  desired_enabled = [bool]$spec.enabled
  enabled = $enabled
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$enabled = if ([bool]$spec.enabled) { "True" } else { "False" }
if ($spec.profile -eq "any") {
  Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled $enabled -ErrorAction SilentlyContinue
} else {
  $name = switch ($spec.profile) { "domain" { "Domain" } "private" { "Private" } default { "Public" } }
  Set-NetFirewallProfile -Profile $name -Enabled $enabled -ErrorAction SilentlyContinue
}
@{changed=$true; enabled=[bool]$spec.enabled} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsUserRightsAssignmentHandler(_WindowsPowerShellResourceHandler):
    resource_type = "windows.user_rights_assignment"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-user-rights")
        started_at = utcnow_iso()
        right_name = str(res.get("right_name") or "").strip()
        if not right_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="right_name",
            )
        principals_raw = res.get("principals")
        principals = (
            [str(v).strip() for v in principals_raw if str(v).strip()]
            if isinstance(principals_raw, list)
            else []
        )
        if ensure == "present" and not principals:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="principals",
            )

        spec = {
            "right_name": right_name,
            "principals": principals,
            "ensure": ensure,
        }

        detect_script = (
            _ps_spec_document(spec)
            + _USER_RIGHTS_PRINCIPAL_HELPERS
            + r"""
$cfg = Join-Path $env:TEMP ("baseliner-rights-detect-" + [guid]::NewGuid().ToString() + ".inf")
secedit /export /cfg $cfg /areas USER_RIGHTS | Out-Null
$line = Get-Content -Path $cfg -ErrorAction SilentlyContinue | Where-Object { $_ -like ("{0}*" -f $spec.right_name) } | Select-Object -First 1
Remove-Item -Path $cfg -ErrorAction SilentlyContinue
$current = @()
if ($line -and ($line -match "^\s*[^=]+=\s*(.*)$")) {
  $rhs = $matches[1]
  if ($rhs) {
    $current = $rhs.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ }
  }
}
$currSet = @{}
foreach ($p in $current) {
  $canonical = Resolve-PrincipalCanonical $p
  if ($canonical) { $currSet[$canonical] = $true }
}
$desiredSet = @{}
foreach ($p in $spec.principals) {
  $canonical = Resolve-PrincipalCanonical $p
  if ($canonical) { $desiredSet[$canonical] = $true }
}
$compliant = $true
if ($spec.ensure -eq "present") {
  foreach ($k in $desiredSet.Keys) {
    if (-not $currSet.ContainsKey($k)) { $compliant = $false; break }
  }
} else {
  foreach ($k in $desiredSet.Keys) {
    if ($currSet.ContainsKey($k)) { $compliant = $false; break }
  }
}
@{
  right_name = $spec.right_name
  current = $current
  desired = $spec.principals
  compliant = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + _USER_RIGHTS_PRINCIPAL_HELPERS
            + r"""
$exportCfg = Join-Path $env:TEMP ("baseliner-rights-export-" + [guid]::NewGuid().ToString() + ".inf")
secedit /export /cfg $exportCfg /areas USER_RIGHTS | Out-Null
$lines = Get-Content -Path $exportCfg -ErrorAction SilentlyContinue
$line = $lines | Where-Object { $_ -like ("{0}*" -f $spec.right_name) } | Select-Object -First 1
$current = @()
if ($line -and ($line -match "^\s*[^=]+=\s*(.*)$")) {
  $rhs = $matches[1]
  if ($rhs) {
    $current = $rhs.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ }
  }
}
$next = @()
if ($spec.ensure -eq "present") {
  $set = @{}
  foreach ($p in $current + $spec.principals) {
    $canonical = Resolve-PrincipalCanonical $p
    if ($canonical -and -not $set.ContainsKey($canonical)) {
      $set[$canonical] = Resolve-PrincipalInfValue $p
    }
  }
  $next = $set.Values
} else {
  $removeSet = @{}
  foreach ($p in $spec.principals) {
    $canonical = Resolve-PrincipalCanonical $p
    if ($canonical) { $removeSet[$canonical] = $true }
  }
  $next = @(
    foreach ($p in $current) {
      $canonical = Resolve-PrincipalCanonical $p
      if (-not ($canonical -and $removeSet.ContainsKey($canonical))) {
        Resolve-PrincipalInfValue $p
      }
    }
  )
}
$rhs = ($next -join ",")
$cfg = Join-Path $env:TEMP ("baseliner-rights-apply-" + [guid]::NewGuid().ToString() + ".inf")
$db = Join-Path $env:TEMP ("baseliner-rights-apply-" + [guid]::NewGuid().ToString() + ".sdb")
$content = @(
  "[Unicode]",
  "Unicode=yes",
  "[Version]",
  'signature="$CHICAGO$"',
  "Revision=1",
  "[Privilege Rights]",
  ("{0} = {1}" -f $spec.right_name, $rhs)
)
Set-Content -Path $cfg -Value $content -Encoding Unicode
secedit /configure /db $db /cfg $cfg /areas USER_RIGHTS | Out-Null
$exit = $LASTEXITCODE
Remove-Item -Path $cfg,$db,$exportCfg -ErrorAction SilentlyContinue
@{changed=($exit -eq 0); command_exit_code=$exit} | ConvertTo-Json -Compress
if ($exit -eq 0) { exit 0 } else { exit $exit }
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )


class WindowsScheduledTaskHandler(_WindowsPowerShellResourceHandler):
    """Manage Windows Scheduled Task presence and enabled/disabled state.

    Supported fields:
      task_name   (required) - task name, e.g. "USO_UxBroker"
      task_path   (optional) - folder path, e.g. "\\Microsoft\\Windows\\UpdateOrchestrator\\"
                               defaults to "\\" (root)
      ensure      (optional) - "present" (default) or "absent"
      enabled     (optional) - true/false to enforce enabled state; omit to skip
    """

    resource_type = "windows.scheduled_task"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid, name, ensure = self._common_meta(res, default_name="windows-scheduled-task")
        started_at = utcnow_iso()
        task_name = str(res.get("task_name") or "").strip()
        if not task_name:
            return self._missing_required(
                rid=rid,
                name=name,
                ordinal=ordinal,
                started_at=started_at,
                missing_field="task_name",
            )
        task_path = str(res.get("task_path") or "\\").strip()
        if not task_path.endswith("\\"):
            task_path += "\\"

        enabled_raw = res.get("enabled")
        enabled_desired: bool | None = None
        if enabled_raw is not None:
            enabled_desired = bool(enabled_raw)

        spec = {
            "task_name": task_name,
            "task_path": task_path,
            "ensure": ensure,
            "enabled": enabled_desired,
        }

        detect_script = (
            _ps_spec_document(spec)
            + r"""
$task = Get-ScheduledTask -TaskName $spec.task_name -TaskPath $spec.task_path `
        -ErrorAction SilentlyContinue
$exists = $null -ne $task
$taskState = if ($exists) { "$($task.State)" } else { $null }
$isEnabled = if ($exists) { $task.State -ne 'Disabled' } else { $null }
$reasons = @()
$compliant = $false
if ($spec.ensure -eq "absent") {
  $compliant = -not $exists
  if ($exists) { $reasons += "task_exists" }
} else {
  if (-not $exists) {
    $reasons += "task_not_found"
  } else {
    $compliant = $true
    if ($null -ne $spec.enabled) {
      $want = [bool]$spec.enabled
      if ($want -and -not $isEnabled) { $compliant = $false; $reasons += "task_disabled" }
      if (-not $want -and $isEnabled)  { $compliant = $false; $reasons += "task_enabled" }
    }
  }
}
@{
  task_name  = $spec.task_name
  task_path  = $spec.task_path
  exists     = $exists
  state      = $taskState
  enabled    = $isEnabled
  reasons    = $reasons
  compliant  = $compliant
} | ConvertTo-Json -Compress
if ($compliant) { exit 0 } else { exit 1 }
"""
        )

        remediate_script = (
            _ps_spec_document(spec)
            + r"""
$task = Get-ScheduledTask -TaskName $spec.task_name -TaskPath $spec.task_path `
        -ErrorAction SilentlyContinue
if ($spec.ensure -eq "absent") {
  if ($null -ne $task) {
    Unregister-ScheduledTask -TaskName $spec.task_name -TaskPath $spec.task_path `
      -Confirm:$false -ErrorAction SilentlyContinue
    @{changed=$true; action="remove"} | ConvertTo-Json -Compress
  } else {
    @{changed=$false; action="no_change"} | ConvertTo-Json -Compress
  }
  exit 0
}
if ($null -eq $task) {
  @{changed=$false; action="task_not_found"; error="cannot create task via policy"} | ConvertTo-Json -Compress
  exit 1
}
if ($null -ne $spec.enabled) {
  $want = [bool]$spec.enabled
  if ($want -and $task.State -eq 'Disabled') {
    Enable-ScheduledTask -TaskName $spec.task_name -TaskPath $spec.task_path `
      -ErrorAction SilentlyContinue | Out-Null
    @{changed=$true; action="enable"} | ConvertTo-Json -Compress
    exit 0
  }
  if (-not $want -and $task.State -ne 'Disabled') {
    Disable-ScheduledTask -TaskName $spec.task_name -TaskPath $spec.task_path `
      -ErrorAction SilentlyContinue | Out-Null
    @{changed=$true; action="disable"} | ConvertTo-Json -Compress
    exit 0
  }
}
@{changed=$false; action="no_change"} | ConvertTo-Json -Compress
exit 0
"""
        )

        detect_timeout_s, remediate_timeout_s, validate_timeout_s = self._timeouts(res)
        return self._execute(
            resource=res,
            rid=rid,
            name=name,
            ordinal=ordinal,
            mode=mode,
            detect_script=detect_script,
            remediate_script=remediate_script,
            validate_script=detect_script,
            detect_timeout_s=detect_timeout_s,
            remediate_timeout_s=remediate_timeout_s,
            validate_timeout_s=validate_timeout_s,
            base_evidence={"meta": spec},
        )
