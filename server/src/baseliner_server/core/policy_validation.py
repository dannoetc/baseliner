from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from baseliner_server.services.device_capabilities import canonical_resource_type


@dataclass(frozen=True)
class PolicyDocError:
    path: str
    message: str


class PolicyDocValidationError(Exception):
    def __init__(self, errors: list[PolicyDocError]) -> None:
        super().__init__("policy document validation failed")
        self.errors = errors


def _coerce_registry_hive(value: str) -> str:
    normalized = value.strip().upper().replace(":", "")
    alias = {
        "HKEY_LOCAL_MACHINE": "HKLM",
        "HKEY_CURRENT_USER": "HKCU",
        "HKEY_CLASSES_ROOT": "HKCR",
        "HKEY_USERS": "HKU",
        "HKEY_CURRENT_CONFIG": "HKCC",
    }
    return alias.get(normalized, normalized)


def _split_registry_path(raw: str) -> tuple[str | None, str | None]:
    value = (raw or "").strip().replace("/", "\\")
    if not value:
        return None, None
    value = value.replace(":\\", "\\").replace(":", "")
    if "\\" not in value:
        return _coerce_registry_hive(value), None
    hive, key_path = value.split("\\", 1)
    hive_norm = _coerce_registry_hive(hive)
    key_path_norm = key_path.strip("\\")
    return hive_norm or None, key_path_norm or None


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
      - windows.registry.value requires hive/key_path/value_name
      - windows.registry.key requires hive/key_path
      - windows.service requires service_name
      - windows.feature requires feature_name
      - windows.local_user requires username; groups must be a list when present
      - windows.local_group requires group_name
      - windows.local_group_member requires group_name + member_name
      - windows.firewall.rule requires rule_name
      - windows.defender.preference requires setting_name + value
      - windows.bitlocker.volume requires mount_point
      - windows.audit_policy requires subcategory + setting
      - windows.firewall.profile requires profile
      - windows.user_rights_assignment requires right_name (+ principals for ensure=present)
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

        raw_rtype = str(nr.get("type") or "").strip().lower()
        rtype = canonical_resource_type(raw_rtype)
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

        elif rtype == "windows.registry.value":
            # Legacy alias from older UI payloads.
            if raw_rtype == "registry.dword":
                nr["type"] = "windows.registry.value"
                path_raw = str(nr.get("path") or "").strip()
                hive_from_path, key_path_from_path = _split_registry_path(path_raw)

                if "hive" not in nr and hive_from_path:
                    nr["hive"] = hive_from_path
                if "key_path" not in nr and "keyPath" not in nr and key_path_from_path:
                    nr["key_path"] = key_path_from_path
                if (
                    "value_name" not in nr
                    and "valueName" not in nr
                    and isinstance(nr.get("name"), str)
                    and str(nr.get("name") or "").strip()
                ):
                    nr["value_name"] = str(nr.get("name") or "").strip()
                if "data" not in nr and "value" in nr:
                    nr["data"] = nr.get("value")
                nr.setdefault("value_type", "DWord")

            hive = nr.get("hive")
            if not hive or not str(hive).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.hive", "is required for windows.registry.value")
                )
            else:
                nr["hive"] = str(hive).strip().upper()

            key_path = nr.get("key_path", nr.get("keyPath"))
            if not key_path or not str(key_path).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.key_path", "is required for windows.registry.value")
                )
            else:
                nr["key_path"] = str(key_path).strip()
                if "keyPath" in nr:
                    del nr["keyPath"]

            value_name = nr.get("value_name", nr.get("valueName"))
            if not value_name or not str(value_name).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.value_name", "is required for windows.registry.value")
                )
            else:
                nr["value_name"] = str(value_name).strip()
                if "valueName" in nr:
                    del nr["valueName"]

            value_type = nr.get("value_type", nr.get("valueType"))
            if value_type is not None:
                vt = str(value_type).strip()
                allowed = {
                    "String",
                    "ExpandString",
                    "MultiString",
                    "Binary",
                    "DWord",
                    "QWord",
                }
                if vt not in allowed:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.value_type",
                            "must be one of String|ExpandString|MultiString|Binary|DWord|QWord",
                        )
                    )
                else:
                    nr["value_type"] = vt
                if "valueType" in nr:
                    del nr["valueType"]

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.registry.key":
            hive = nr.get("hive")
            if not hive or not str(hive).strip():
                errors.append(PolicyDocError(f"{pfx}.hive", "is required for windows.registry.key"))
            else:
                nr["hive"] = str(hive).strip().upper()

            key_path = nr.get("key_path", nr.get("keyPath"))
            if not key_path or not str(key_path).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.key_path", "is required for windows.registry.key")
                )
            else:
                nr["key_path"] = str(key_path).strip()
                if "keyPath" in nr:
                    del nr["keyPath"]

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.service":
            service_name = nr.get("service_name", nr.get("serviceName"))
            if not service_name or not str(service_name).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.service_name", "is required for windows.service")
                )
            else:
                nr["service_name"] = str(service_name).strip()
                if "serviceName" in nr:
                    del nr["serviceName"]

            startup_type = nr.get("startup_type", nr.get("startupType"))
            if startup_type is not None:
                st = str(startup_type).strip().lower()
                if st not in {"auto", "manual", "disabled"}:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.startup_type",
                            "must be one of auto|manual|disabled when present",
                        )
                    )
                nr["startup_type"] = st
                if "startupType" in nr:
                    del nr["startupType"]

            state = nr.get("state")
            if state is not None:
                sv = str(state).strip().lower()
                if sv not in {"running", "stopped"}:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.state",
                            "must be one of running|stopped when present",
                        )
                    )
                nr["state"] = sv

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.feature":
            feature_name = nr.get("feature_name", nr.get("featureName"))
            if not feature_name or not str(feature_name).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.feature_name", "is required for windows.feature")
                )
            else:
                nr["feature_name"] = str(feature_name).strip()
                if "featureName" in nr:
                    del nr["featureName"]

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.local_user":
            username = nr.get("username")
            if not username or not str(username).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.username", "is required for windows.local_user")
                )
            else:
                nr["username"] = str(username).strip()

            groups = nr.get("groups")
            if groups is not None:
                if not isinstance(groups, list):
                    errors.append(PolicyDocError(f"{pfx}.groups", "must be a list when present"))
                else:
                    nr["groups"] = [str(g).strip() for g in groups if str(g).strip()]

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.local_group":
            group_name = nr.get("group_name", nr.get("groupName"))
            if not group_name or not str(group_name).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.group_name", "is required for windows.local_group")
                )
            else:
                nr["group_name"] = str(group_name).strip()
                if "groupName" in nr:
                    del nr["groupName"]

            description = nr.get("description")
            if description is not None:
                nr["description"] = str(description)

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.local_group_member":
            group_name = nr.get("group_name", nr.get("groupName"))
            if not group_name or not str(group_name).strip():
                errors.append(
                    PolicyDocError(
                        f"{pfx}.group_name", "is required for windows.local_group_member"
                    )
                )
            else:
                nr["group_name"] = str(group_name).strip()
                if "groupName" in nr:
                    del nr["groupName"]

            member_name = nr.get("member_name", nr.get("memberName"))
            if not member_name or not str(member_name).strip():
                errors.append(
                    PolicyDocError(
                        f"{pfx}.member_name", "is required for windows.local_group_member"
                    )
                )
            else:
                nr["member_name"] = str(member_name).strip()
                if "memberName" in nr:
                    del nr["memberName"]

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.firewall.rule":
            rule_name = nr.get("rule_name", nr.get("ruleName"))
            if not rule_name or not str(rule_name).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.rule_name", "is required for windows.firewall.rule")
                )
            else:
                nr["rule_name"] = str(rule_name).strip()
                if "ruleName" in nr:
                    del nr["ruleName"]

            for field, allowed in (
                ("action", {"allow", "block"}),
                ("direction", {"inbound", "outbound"}),
                ("protocol", {"tcp", "udp", "any"}),
            ):
                val = nr.get(field)
                if val is None:
                    continue
                sval = str(val).strip().lower()
                if sval and sval not in allowed:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.{field}",
                            f"must be one of {'|'.join(sorted(allowed))} when present",
                        )
                    )
                nr[field] = sval

            enabled = nr.get("enabled")
            if enabled is not None and not isinstance(enabled, bool):
                errors.append(PolicyDocError(f"{pfx}.enabled", "must be boolean when present"))

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.defender.preference":
            setting_name = nr.get("setting_name", nr.get("settingName"))
            if not setting_name or not str(setting_name).strip():
                errors.append(
                    PolicyDocError(
                        f"{pfx}.setting_name",
                        "is required for windows.defender.preference",
                    )
                )
            else:
                nr["setting_name"] = str(setting_name).strip()
                if "settingName" in nr:
                    del nr["settingName"]

            if "value" not in nr:
                errors.append(
                    PolicyDocError(f"{pfx}.value", "is required for windows.defender.preference")
                )

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.bitlocker.volume":
            mount_point = nr.get("mount_point", nr.get("mountPoint"))
            if not mount_point or not str(mount_point).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.mount_point", "is required for windows.bitlocker.volume")
                )
            else:
                nr["mount_point"] = str(mount_point).strip()
                if "mountPoint" in nr:
                    del nr["mountPoint"]

            protection_status = nr.get("protection_status", nr.get("protectionStatus"))
            if protection_status is not None:
                ps = str(protection_status).strip().lower()
                if ps not in {"on", "off"}:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.protection_status", "must be one of on|off when present"
                        )
                    )
                nr["protection_status"] = ps
                if "protectionStatus" in nr:
                    del nr["protectionStatus"]

            min_enc = nr.get("min_encryption_percentage", nr.get("minEncryptionPercentage"))
            if min_enc is not None:
                try:
                    min_enc_i = int(min_enc)
                    if min_enc_i < 0 or min_enc_i > 100:
                        raise ValueError()
                    nr["min_encryption_percentage"] = min_enc_i
                except Exception:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.min_encryption_percentage",
                            "must be an integer between 0 and 100 when present",
                        )
                    )
                if "minEncryptionPercentage" in nr:
                    del nr["minEncryptionPercentage"]

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.audit_policy":
            subcategory = nr.get("subcategory")
            if not subcategory or not str(subcategory).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.subcategory", "is required for windows.audit_policy")
                )
            else:
                nr["subcategory"] = str(subcategory).strip()

            setting = nr.get("setting")
            if not setting or not str(setting).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.setting", "is required for windows.audit_policy")
                )
            else:
                sv = str(setting).strip().lower()
                if sv not in {"success", "failure", "success_and_failure", "no_auditing"}:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.setting",
                            "must be one of success|failure|success_and_failure|no_auditing",
                        )
                    )
                nr["setting"] = sv

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.firewall.profile":
            profile = nr.get("profile")
            if not profile or not str(profile).strip():
                errors.append(
                    PolicyDocError(f"{pfx}.profile", "is required for windows.firewall.profile")
                )
            else:
                pv = str(profile).strip().lower()
                if pv not in {"domain", "private", "public", "any"}:
                    errors.append(
                        PolicyDocError(f"{pfx}.profile", "must be one of domain|private|public|any")
                    )
                nr["profile"] = pv

            enabled = nr.get("enabled")
            if enabled is not None and not isinstance(enabled, bool):
                errors.append(PolicyDocError(f"{pfx}.enabled", "must be boolean when present"))

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

        elif rtype == "windows.user_rights_assignment":
            right_name = nr.get("right_name", nr.get("rightName"))
            if not right_name or not str(right_name).strip():
                errors.append(
                    PolicyDocError(
                        f"{pfx}.right_name", "is required for windows.user_rights_assignment"
                    )
                )
            else:
                nr["right_name"] = str(right_name).strip()
                if "rightName" in nr:
                    del nr["rightName"]

            principals = nr.get("principals")
            if principals is not None:
                if not isinstance(principals, list):
                    errors.append(
                        PolicyDocError(f"{pfx}.principals", "must be a list when present")
                    )
                else:
                    nr["principals"] = [str(p).strip() for p in principals if str(p).strip()]

            ensure = str(nr.get("ensure") or "present").strip().lower()
            if ensure not in ("present", "absent"):
                errors.append(PolicyDocError(f"{pfx}.ensure", "must be 'present' or 'absent'"))
            nr["ensure"] = ensure

            if ensure == "present" and not nr.get("principals"):
                errors.append(
                    PolicyDocError(
                        f"{pfx}.principals",
                        "is required for windows.user_rights_assignment when ensure='present'",
                    )
                )
        elif rtype == "baseliner.agent.settings":
            settings_obj = nr.get("settings")
            if not isinstance(settings_obj, dict):
                errors.append(
                    PolicyDocError(
                        f"{pfx}.settings",
                        "is required and must be an object for baseliner.agent.settings",
                    )
                )
                out_resources.append(nr)
                continue

            allowed_keys = {
                "poll_interval_seconds",
                "heartbeat_interval_seconds",
                "command_poll_interval_seconds",
                "command_burst_repoll_limit",
                "command_burst_repoll_delay_seconds",
                "drift_sweep_interval_seconds",
                "jitter_seconds",
                "allow_run_library_script_commands",
                "queue_warn_depth",
                "queue_warn_oldest_seconds",
            }
            int_ranges: dict[str, tuple[int, int]] = {
                "poll_interval_seconds": (1, 86400),
                "heartbeat_interval_seconds": (0, 86400),
                "command_poll_interval_seconds": (1, 3600),
                "command_burst_repoll_limit": (0, 20),
                "command_burst_repoll_delay_seconds": (0, 120),
                "drift_sweep_interval_seconds": (300, 2592000),
                "jitter_seconds": (0, 300),
                "queue_warn_depth": (1, 50000),
                "queue_warn_oldest_seconds": (60, 604800),
            }

            out_settings: dict[str, Any] = {}
            for key, value in settings_obj.items():
                skey = str(key or "").strip()
                if not skey:
                    continue
                if skey not in allowed_keys:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.settings.{skey}",
                            "is not a supported baseliner.agent.settings key",
                        )
                    )
                    continue
                if skey == "allow_run_library_script_commands":
                    if not isinstance(value, bool):
                        errors.append(
                            PolicyDocError(
                                f"{pfx}.settings.{skey}",
                                "must be boolean",
                            )
                        )
                        continue
                    out_settings[skey] = value
                    continue

                lo, hi = int_ranges[skey]
                if isinstance(value, bool):
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.settings.{skey}",
                            f"must be an integer between {lo} and {hi}",
                        )
                    )
                    continue
                try:
                    iv = int(value)
                except Exception:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.settings.{skey}",
                            f"must be an integer between {lo} and {hi}",
                        )
                    )
                    continue
                if iv < lo or iv > hi:
                    errors.append(
                        PolicyDocError(
                            f"{pfx}.settings.{skey}",
                            f"must be an integer between {lo} and {hi}",
                        )
                    )
                    continue
                out_settings[skey] = iv

            nr["settings"] = out_settings

        # Unknown types: keep as-is (MVP), only require type/id.
        out_resources.append(nr)

    out_doc["resources"] = out_resources

    if errors:
        raise PolicyDocValidationError(errors)

    return out_doc
