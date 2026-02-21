from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PolicyDocError:
    path: str
    message: str


class PolicyDocValidationError(Exception):
    def __init__(self, errors: list[PolicyDocError]) -> None:
        super().__init__("policy document validation failed")
        self.errors = errors


def validate_and_normalize_document(document: Any) -> dict[str, Any]:
    """
    Validate + normalize a policy document.

    Normalization rules (MVP):
      - document must be dict (or None => {"resources": []})
      - document.resources must be a list (or missing/None => [])
      - resource.type is required; normalized to lowercase
      - resource.id is required; normalized to lowercase
          - for winget.package: if id missing but package_id exists -> id = package_id.lower()

    Known-type validation (MVP):
      - winget.package requires package_id; ensure in {"present","absent"} (default: present)
      - script.powershell requires script or path; timeout_seconds if present must be int > 0
    """
    if document is None:
        return {"resources": []}

    if not isinstance(document, dict):
        raise PolicyDocValidationError([PolicyDocError("document", "must be an object")])

    raw_resources = document.get("resources", [])
    if raw_resources is None:
        raw_resources = []

    errors: list[PolicyDocError] = []

    if not isinstance(raw_resources, list):
        raise PolicyDocValidationError([PolicyDocError("document.resources", "must be a list")])

    out_doc: dict[str, Any] = dict(document)
    out_resources: list[dict[str, Any]] = []

    for i, r in enumerate(raw_resources):
        pfx = f"document.resources[{i}]"

        if not isinstance(r, dict):
            errors.append(PolicyDocError(pfx, "must be an object"))
            continue

        nr: dict[str, Any] = dict(r)

        # Backwards-compatible alias used by some UI payloads.
        if "resource_id" in nr and "id" not in nr and nr.get("resource_id") is not None:
            nr["id"] = nr.get("resource_id")

        rtype = str(nr.get("type") or "").strip().lower()
        if not rtype:
            errors.append(PolicyDocError(f"{pfx}.type", "is required"))
            out_resources.append(nr)
            continue

        nr["type"] = rtype

        rid = nr.get("id")
        rid_str = str(rid).strip().lower() if rid is not None else ""

        # Auto-fill id for winget.package if missing and package_id is present
        if not rid_str and rtype == "winget.package":
            pkg = nr.get("package_id") or nr.get("packageId")
            if pkg:
                rid_str = str(pkg).strip().lower()

        if not rid_str:
            errors.append(PolicyDocError(f"{pfx}.id", "is required"))
        else:
            nr["id"] = rid_str

        controls_raw = nr.get("controls")
        if controls_raw is not None:
            if not isinstance(controls_raw, list):
                errors.append(PolicyDocError(f"{pfx}.controls", "must be a list when present"))
            else:
                controls_out: list[dict[str, Any]] = []
                for ci, c in enumerate(controls_raw):
                    cpfx = f"{pfx}.controls[{ci}]"
                    if not isinstance(c, dict):
                        errors.append(PolicyDocError(cpfx, "must be an object"))
                        continue
                    framework = str(c.get("framework") or "").strip()
                    control_id = str(c.get("control_id") or c.get("controlId") or "").strip()
                    title = str(c.get("title") or "").strip()
                    severity = str(c.get("severity") or "").strip().lower()
                    if not framework:
                        errors.append(PolicyDocError(f"{cpfx}.framework", "is required"))
                    if not control_id:
                        errors.append(PolicyDocError(f"{cpfx}.control_id", "is required"))
                    if not title:
                        errors.append(PolicyDocError(f"{cpfx}.title", "is required"))
                    if severity not in {"critical", "high", "medium", "low"}:
                        errors.append(
                            PolicyDocError(
                                f"{cpfx}.severity",
                                "must be one of critical|high|medium|low",
                            )
                        )
                    entry: dict[str, Any] = {
                        "framework": framework,
                        "control_id": control_id,
                        "title": title,
                        "severity": severity if severity else "medium",
                    }
                    if c.get("description") is not None:
                        entry["description"] = str(c.get("description") or "")
                    refs = c.get("references")
                    if refs is not None:
                        if isinstance(refs, list):
                            entry["references"] = [str(x) for x in refs]
                        else:
                            errors.append(PolicyDocError(f"{cpfx}.references", "must be a list"))
                    tags = c.get("tags")
                    if tags is not None:
                        if isinstance(tags, list):
                            entry["tags"] = [str(x) for x in tags]
                        else:
                            errors.append(PolicyDocError(f"{cpfx}.tags", "must be a list"))
                    controls_out.append(entry)
                nr["controls"] = controls_out

        # Normalize ensure (if present)
        if "ensure" in nr and nr["ensure"] is not None:
            nr["ensure"] = str(nr["ensure"]).strip().lower()

        # ---- Type-specific validation ----
        if rtype == "winget.package":
            # accept packageId legacy
            pkg = nr.get("package_id") or nr.get("packageId")
            if not pkg or not str(pkg).strip():
                errors.append(PolicyDocError(f"{pfx}.package_id", "is required for winget.package"))
            else:
                nr["package_id"] = str(pkg).strip()
                if "packageId" in nr:
                    del nr["packageId"]

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

            def _validate_script_timeout(key: str) -> None:
                if key not in nr:
                    return
                try:
                    t = int(nr[key])
                    if t <= 0:
                        raise ValueError()
                    nr[key] = t
                except Exception:
                    errors.append(
                        PolicyDocError(f"{pfx}.{key}", "must be a positive integer when present")
                    )

            def _validate_script_ref(key: str, expected_kind: str) -> None:
                ref = nr.get(key)
                if ref is None:
                    return
                if not isinstance(ref, dict):
                    errors.append(PolicyDocError(f"{pfx}.{key}", "must be an object"))
                    return
                rid = ref.get("id")
                if not rid:
                    errors.append(PolicyDocError(f"{pfx}.{key}.id", "is required"))
                else:
                    try:
                        ref["id"] = str(uuid.UUID(str(rid)))
                    except Exception:
                        errors.append(PolicyDocError(f"{pfx}.{key}.id", "must be a UUID"))
                kind_val = str(ref.get("kind") or expected_kind).strip().lower()
                if kind_val and kind_val != expected_kind:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.{key}.kind", f"must be '{expected_kind}' when present"
                        )
                    )
                ref["kind"] = expected_kind
                sha = ref.get("sha256")
                if not sha or not str(sha).strip():
                    errors.append(PolicyDocError(f"{pfx}.{key}.sha256", "is required"))
                else:
                    ref["sha256"] = str(sha).strip()

            if "preInstallTimeoutSeconds" in nr and "pre_install_timeout_seconds" not in nr:
                nr["pre_install_timeout_seconds"] = nr["preInstallTimeoutSeconds"]
                del nr["preInstallTimeoutSeconds"]
            if "postInstallTimeoutSeconds" in nr and "post_install_timeout_seconds" not in nr:
                nr["post_install_timeout_seconds"] = nr["postInstallTimeoutSeconds"]
                del nr["postInstallTimeoutSeconds"]

            pre_script = nr.get("pre_install_script") or nr.get("preInstallScript")
            post_script = nr.get("post_install_script") or nr.get("postInstallScript")
            pre_ref = nr.get("pre_install_ref") or nr.get("preInstallRef")
            post_ref = nr.get("post_install_ref") or nr.get("postInstallRef")

            if pre_script:
                nr["pre_install_script"] = str(pre_script)
                if "preInstallScript" in nr:
                    del nr["preInstallScript"]
            if post_script:
                nr["post_install_script"] = str(post_script)
                if "postInstallScript" in nr:
                    del nr["postInstallScript"]
            if pre_ref and "preInstallRef" in nr:
                del nr["preInstallRef"]
            if post_ref and "postInstallRef" in nr:
                del nr["postInstallRef"]

            if pre_script and pre_ref:
                errors.append(
                    PolicyDocError(
                        f"{pfx}.pre_install_script",
                        "cannot specify both pre_install_script and pre_install_ref",
                    )
                )
            if post_script and post_ref:
                errors.append(
                    PolicyDocError(
                        f"{pfx}.post_install_script",
                        "cannot specify both post_install_script and post_install_ref",
                    )
                )

            _validate_script_timeout("pre_install_timeout_seconds")
            _validate_script_timeout("post_install_timeout_seconds")
            _validate_script_ref("pre_install_ref", "pre_install")
            _validate_script_ref("post_install_ref", "post_install")

        elif rtype == "script.powershell":
            # allow inline script or filesystem path
            script = nr.get("script")
            path = nr.get("path")
            if (not script or not str(script).strip()) and (not path or not str(path).strip()):
                errors.append(PolicyDocError(pfx, "script.powershell requires 'script' or 'path'"))

            # normalize timeout_seconds (accept timeoutSeconds)
            ts = nr.get("timeout_seconds", nr.get("timeoutSeconds"))
            if ts is not None:
                try:
                    ts_i = int(ts)
                    if ts_i <= 0:
                        raise ValueError()
                    nr["timeout_seconds"] = ts_i
                except Exception:
                    errors.append(
                        PolicyDocError(f"{pfx}.timeout_seconds", "must be a positive integer")
                    )
                if "timeoutSeconds" in nr:
                    del nr["timeoutSeconds"]

        # Unknown types: keep as-is (MVP), only require type/id.
        out_resources.append(nr)

    out_doc["resources"] = out_resources

    if errors:
        raise PolicyDocValidationError(errors)

    return out_doc
