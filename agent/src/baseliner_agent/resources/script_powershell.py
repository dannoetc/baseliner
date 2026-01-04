from __future__ import annotations

from pathlib import Path
from typing import Any

from baseliner_agent.powershell import run_ps, run_ps_file
from baseliner_agent.results import ItemResult, Status


def truncate(s: str, n: int = 2000) -> str:
    s = s or ""
    return s if len(s) <= n else s[: n - 3] + "..."


def _pick_script(res: dict[str, Any], *keys: str) -> str | None:
    for k in keys:
        v = res.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return None


def _pick_timeout(res: dict[str, Any], *keys: str, default: int) -> int:
    for k in keys:
        v = res.get(k)
        if isinstance(v, int) and v > 0:
            return v
        if isinstance(v, str) and v.strip().isdigit():
            return int(v.strip())
    return default


class PowerShellScriptHandler:
    resource_type = "script.powershell"

    def run(self, res: dict[str, Any], *, ordinal: int, mode: str) -> ItemResult:
        rid = str(res.get("id") or "").strip() or "powershell"
        name = res.get("name") or rid

        ensure = str(res.get("ensure") or "present").strip().lower()
        if ensure not in ("present", "absent"):
            ensure = "present"

        def is_compliant(exit_code: int) -> bool:
            # 124 is our timeout sentinel; never treat timeouts as compliant.
            if exit_code == 124:
                return False
            if ensure == "absent":
                # Convention: detect should return 0 when present, 1 when absent.
                return exit_code == 1
            return exit_code == 0

        # Detect can be inline script or a script path.
        detect_script = _pick_script(res, "detect", "script", "check", "test")
        remediate_script = _pick_script(res, "remediate", "remediation", "fix", "remediate_script")

        detect_path = res.get("detect_path")
        remediate_path = (
            res.get("remediate_path") or res.get("remediation_path") or res.get("fix_path")
        )

        detect_timeout_s = _pick_timeout(
            res,
            "detect_timeout_seconds",
            "detect_timeout_s",
            default=_pick_timeout(res, "timeout_seconds", default=600),
        )
        remediate_timeout_s = _pick_timeout(
            res,
            "remediate_timeout_seconds",
            "remediate_timeout_s",
            default=_pick_timeout(res, "timeout_seconds", default=600),
        )
        validate_timeout_s = _pick_timeout(
            res,
            "validate_timeout_seconds",
            "validate_timeout_s",
            default=_pick_timeout(res, "timeout_seconds", default=600),
        )

        if not detect_script and not isinstance(detect_path, (str, Path)):
            item = {
                "resource_type": self.resource_type,
                "resource_id": rid,
                "resource_name": name,
                "ordinal": ordinal,
                "status": "skip",
                "changed": False,
                "compliant_before": None,
                "compliant_after": None,
                "evidence": {
                    "error": {"type": "missing_detect", "message": "missing detect script/path"}
                },
            }
            return ItemResult(success=False, status=Status.error, item=item)

        # Detect
        detect_kind = "inline"
        if detect_script:
            det = run_ps(detect_script, timeout_s=detect_timeout_s)
        else:
            det = run_ps_file(detect_path, timeout_s=detect_timeout_s)  # type: ignore[arg-type]
            detect_kind = "file"

        if det.exit_code == 124:
            item = {
                "resource_type": self.resource_type,
                "resource_id": rid,
                "resource_name": name,
                "ordinal": ordinal,
                "status": "fail",
                "changed": False,
                "compliant_before": None,
                "compliant_after": None,
                "status_detect": "fail",
                "evidence": {
                    "meta": {"ensure": ensure},
                    "detect": {
                        "kind": detect_kind,
                        "engine": det.engine,
                        "exit_code": det.exit_code,
                        "stdout": truncate(det.stdout),
                        "stderr": truncate(det.stderr),
                    },
                    "error": {"type": "timeout", "message": "detect script timed out"},
                },
            }
            return ItemResult(success=False, status=Status.error, item=item)

        compliant_before = is_compliant(det.exit_code)
        status_detect = "ok" if compliant_before else "fail"

        evidence: dict[str, Any] = {
            "meta": {
                "ensure": ensure,
                "detect_timeout_seconds": detect_timeout_s,
                "remediate_timeout_seconds": remediate_timeout_s,
                "validate_timeout_seconds": validate_timeout_s,
            },
            "detect": {
                "kind": detect_kind,
                "engine": det.engine,
                "exit_code": det.exit_code,
                "stdout": truncate(det.stdout),
                "stderr": truncate(det.stderr),
            },
        }

        # If already compliant, we're done.
        if compliant_before:
            item = {
                "resource_type": self.resource_type,
                "resource_id": rid,
                "resource_name": name,
                "ordinal": ordinal,
                "status": "ok",
                "changed": False,
                "compliant_before": True,
                "compliant_after": True,
                "status_detect": status_detect,
                "status_remediate": "skip",
                "status_validate": "skip",
                "evidence": evidence,
            }
            return ItemResult(success=True, status=Status.ok, item=item)

        # If not enforce, stop after detect.
        if str(mode or "").lower() != "enforce":
            item = {
                "resource_type": self.resource_type,
                "resource_id": rid,
                "resource_name": name,
                "ordinal": ordinal,
                "status": "fail",
                "changed": False,
                "compliant_before": compliant_before,
                "compliant_after": None,
                "status_detect": status_detect,
                "status_remediate": "skip",
                "status_validate": "skip",
                "evidence": evidence,
            }
            return ItemResult(success=False, status=Status.fail, item=item)

        # Remediate requires inline script or a file path.
        if not remediate_script and not isinstance(remediate_path, (str, Path)):
            item = {
                "resource_type": self.resource_type,
                "resource_id": rid,
                "resource_name": name,
                "ordinal": ordinal,
                "status": "fail",
                "changed": False,
                "compliant_before": compliant_before,
                "compliant_after": None,
                "status_detect": status_detect,
                "status_remediate": "fail",
                "status_validate": "skip",
                "evidence": {
                    **evidence,
                    "error": {
                        "type": "missing_remediate",
                        "message": "missing remediate script/path",
                    },
                },
            }
            return ItemResult(success=False, status=Status.fail, item=item)

        remediate_kind = "inline"
        if remediate_script:
            rem = run_ps(remediate_script, timeout_s=remediate_timeout_s)
        else:
            rem = run_ps_file(remediate_path, timeout_s=remediate_timeout_s)  # type: ignore[arg-type]
            remediate_kind = "file"

        status_remediate = "ok" if rem.exit_code == 0 else "fail"
        changed = rem.exit_code == 0

        evidence["remediate"] = {
            "kind": remediate_kind,
            "engine": rem.engine,
            "exit_code": rem.exit_code,
            "stdout": truncate(rem.stdout),
            "stderr": truncate(rem.stderr),
        }

        if rem.exit_code == 124:
            item = {
                "resource_type": self.resource_type,
                "resource_id": rid,
                "resource_name": name,
                "ordinal": ordinal,
                "status": "fail",
                "changed": False,
                "compliant_before": compliant_before,
                "compliant_after": None,
                "status_detect": status_detect,
                "status_remediate": "fail",
                "status_validate": "skip",
                "evidence": {
                    **evidence,
                    "error": {"type": "timeout", "message": "remediate script timed out"},
                },
            }
            return ItemResult(success=False, status=Status.fail, item=item)

        # Validate (re-run detect)
        if detect_script:
            val = run_ps(detect_script, timeout_s=validate_timeout_s)
        else:
            val = run_ps_file(detect_path, timeout_s=validate_timeout_s)  # type: ignore[arg-type]

        compliant_after = is_compliant(val.exit_code)
        status_validate = "ok" if compliant_after else "fail"
        evidence["validate"] = {
            "engine": val.engine,
            "exit_code": val.exit_code,
            "stdout": truncate(val.stdout),
            "stderr": truncate(val.stderr),
        }

        success = bool(changed) and bool(compliant_after)
        error: dict[str, Any] | None = None
        if val.exit_code == 124:
            status_validate = "fail"
            success = False
            error = {"type": "timeout", "message": "validate script timed out"}
        elif not success:
            error = {
                "type": "validation_failed",
                "message": "remediation did not result in compliance",
            }

        item = {
            "resource_type": self.resource_type,
            "resource_id": rid,
            "resource_name": name,
            "ordinal": ordinal,
            "status": "ok" if success else "fail",
            "changed": changed,
            "compliant_before": compliant_before,
            "compliant_after": compliant_after,
            "status_detect": status_detect,
            "status_remediate": status_remediate,
            "status_validate": status_validate,
            "evidence": evidence if error is None else {**evidence, "error": error},
        }
        return ItemResult(success=success, status=Status.ok if success else Status.fail, item=item)
