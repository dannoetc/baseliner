from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .catalog import CatalogEntry, load_catalog
from .http import ApiError, ControlPlaneClient, TenantClient
from .models import ValidationDecision, WingetTarget
from .winget import (
    collect_local_install_evidence,
    detect,
    install,
    is_detected,
    package_exists,
    parse_detected_version,
    truncate,
    uninstall,
    uninstall_with_registry_fallback,
    utcnow_iso,
)


def _json_canonical(data: dict[str, Any]) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def _extract_winget_target(
    item_detail: dict[str, Any],
    *,
    version: str,
    package_id_override: str | None,
    source_override: str | None,
) -> WingetTarget:
    versions = item_detail.get("versions") or []
    entry = next((it for it in versions if str(it.get("version")) == version), None)
    if entry is None:
        raise ValueError(f"version '{version}' not found on software item")

    definition = entry.get("definitionJson") or {}
    winget_obj = definition.get("winget") if isinstance(definition, dict) else {}
    winget_obj = winget_obj if isinstance(winget_obj, dict) else {}

    package_id = (
        package_id_override
        or winget_obj.get("package_id")
        or entry.get("wingetId")
        or item_detail.get("winget_id")
    )
    if not package_id or not isinstance(package_id, str):
        raise ValueError("unable to resolve winget package id from software definition")

    source = source_override or winget_obj.get("source") or entry.get("sourceType") or "winget"
    desired_mode = str(winget_obj.get("desired_version_mode") or "").strip().lower()
    desired_version = winget_obj.get("desired_version")
    expected_version = None
    if desired_mode == "exact" and isinstance(desired_version, str) and desired_version.strip():
        expected_version = desired_version.strip()

    return WingetTarget(
        package_id=package_id.strip(),
        source=str(source).strip() or "winget",
        expected_version=expected_version,
    )


def build_decision(
    *,
    install_exit_code: int,
    detected: bool,
    detected_version: str | None,
    expected_version: str | None,
    failed_signals: list[str],
) -> ValidationDecision:
    blockers: list[str] = []
    if install_exit_code != 0:
        blockers.append(f"install_exit_code={install_exit_code}")
    if not detected:
        blockers.append("detect_failed")
    if expected_version and detected and detected_version != expected_version:
        blockers.append(
            f"detected_version_mismatch(expected={expected_version}, observed={detected_version})"
        )
    blockers.extend(failed_signals)
    return ValidationDecision(
        ready_for_validation_decision=(len(blockers) == 0),
        blocking_reasons=blockers,
    )


def _signal(
    cp: ControlPlaneClient,
    *,
    item_id: str,
    version: str,
    signal_key: str,
    signal_value: Any,
    signal_level: str,
    source: str = "agent",
) -> None:
    cp.add_validation_evidence(
        item_id=item_id,
        version=version,
        signal_key=signal_key,
        signal_value=signal_value,
        signal_level=signal_level,
        source=source,
        collected_at=utcnow_iso(),
    )


def _persist_run_artifact(correlation_id: str, payload: dict[str, Any]) -> str:
    root = Path("C:/ProgramData/Baseliner/validation-runs") / correlation_id
    root.mkdir(parents=True, exist_ok=True)
    output_path = root / "result.json"
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return str(output_path)


def _resolve_validation_version(item_detail: dict[str, Any], requested_version: str) -> str:
    requested = str(requested_version or "").strip()
    if requested.lower() != "latest":
        return requested
    latest = str(item_detail.get("latestVersion") or "").strip()
    if latest:
        return latest
    versions = item_detail.get("versions") or []
    if versions:
        first = str((versions[0] or {}).get("version") or "").strip()
        if first:
            return first
    return requested


def _iso_to_dt(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _find_run_item_for_package(
    run_detail: dict[str, Any], package_id: str
) -> dict[str, Any] | None:
    package_token = package_id.strip().lower()
    for item in run_detail.get("items") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("resource_type") or "").strip().lower() != "winget.package":
            continue
        resource_id = str(item.get("resource_id") or "").strip().lower()
        if resource_id == package_token:
            return item
        evidence = item.get("evidence") if isinstance(item.get("evidence"), dict) else {}
        for stage in ("detect", "validate", "remediate"):
            stage_data = evidence.get(stage) if isinstance(evidence.get(stage), dict) else {}
            requested = str(stage_data.get("requested_package_id") or "").strip().lower()
            if requested == package_token:
                return item
    return None


def validate_winget(
    *,
    cp_base_url: str,
    cp_admin_key: str,
    item_id: str,
    version: str,
    validation_profile: str,
    correlation_id: str | None = None,
    keep_installed: bool = True,
    skip_preclean: bool = True,
    package_id_override: str | None = None,
    source_override: str | None = None,
    agent_driven: bool = False,
    tenant_base_url: str | None = None,
    tenant_admin_key: str | None = None,
    tenant_id: str | None = None,
    device_key: str | None = None,
    clear_assignments: bool = False,
    agent_timeout_seconds: int = 900,
) -> dict[str, Any]:
    cp = ControlPlaneClient(base_url=cp_base_url, admin_key=cp_admin_key)
    correlation_id = correlation_id or str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    item_detail = cp.get_software_item(item_id)
    version = _resolve_validation_version(item_detail, version)

    start_status = "in_testing"
    try:
        cp.update_validation(
            item_id=item_id,
            version=version,
            status=start_status,
            validation_profile=validation_profile,
            decision_summary="validation run started",
            reason="local validator execution",
            correlation_id=correlation_id,
        )
    except ApiError as exc:
        # Some versions may already be in terminal states (for example `validated`)
        # and disallow transitions back to in_testing. Treat this as a retest flow.
        if "invalid transition" not in str(exc).lower():
            raise
        existing_validation = cp.get_software_validation(item_id=item_id, version=version)
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="validation.state.transition_skipped",
            signal_value={
                "requested_status": start_status,
                "current_status": existing_validation.get("status"),
                "reason": str(exc),
            },
            signal_level="warn",
            source="ci",
        )

    target = _extract_winget_target(
        item_detail,
        version=version,
        package_id_override=package_id_override,
        source_override=source_override,
    )

    failed_signals: list[str] = []

    if agent_driven:
        required = {
            "tenant_base_url": tenant_base_url,
            "tenant_admin_key": tenant_admin_key,
            "tenant_id": tenant_id,
            "device_key": device_key,
        }
        missing = [k for k, v in required.items() if not (isinstance(v, str) and v.strip())]
        if missing:
            raise ValueError(f"missing required agent-driven arguments: {', '.join(missing)}")

        tenant = TenantClient(
            base_url=str(tenant_base_url),
            admin_key=str(tenant_admin_key),
            tenant_id=str(tenant_id),
        )
        devices = tenant.list_devices(limit=500, offset=0, include_health=True)
        device = next(
            (
                d
                for d in (devices.get("items") or [])
                if str(d.get("device_key") or "").strip().lower() == str(device_key).strip().lower()
            ),
            None,
        )
        if not isinstance(device, dict):
            raise ValueError(f"device not found for device_key '{device_key}'")
        device_id = str(device.get("id") or "").strip()
        if not device_id:
            raise ValueError("device id missing from tenant API response")

        if clear_assignments:
            cleared = tenant.clear_device_assignments(device_id=device_id)
            _signal(
                cp,
                item_id=item_id,
                version=version,
                signal_key="agent.assignments.cleared",
                signal_value=cleared,
                signal_level="warn",
                source="agent",
            )

        policy_name = (
            f"validation-agent-{str(item_detail.get('name') or target.package_id)}-"
            f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
        )
        policy_name = policy_name.replace(" ", "-").replace("/", "-").replace("\\", "-")[:120]
        policy_upsert = tenant.upsert_policy(
            name=policy_name,
            description=(
                f"software-validator agent-driven winget validation policy for {target.package_id}"
            ),
            package_id=target.package_id,
            source=target.source,
            expected_version=target.expected_version,
        )
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="agent.policy.upsert",
            signal_value=policy_upsert,
            signal_level="info",
            source="agent",
        )

        assignment = tenant.assign_policy(
            device_id=device_id, policy_name=policy_name, mode="enforce", priority=100
        )
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="agent.policy.assignment",
            signal_value=assignment,
            signal_level="info" if assignment.get("ok") else "fail",
            source="agent",
        )
        if not bool(assignment.get("ok")):
            failed_signals.append("agent.policy.assignment")

        trigger_created_at = datetime.now(timezone.utc)
        command = tenant.enqueue_trigger_run(
            tenant_id=str(tenant_id),
            device_id=device_id,
            reason=f"software-validator {correlation_id}",
            priority=40,
            ttl_seconds=max(120, int(agent_timeout_seconds)),
        )
        command_id = str(command.get("id") or "").strip()
        if not command_id:
            raise ValueError("tenant command enqueue did not return command id")

        deadline = time.time() + max(120, int(agent_timeout_seconds))
        terminal = {"succeeded", "failed", "canceled", "expired"}
        command_state = command
        while time.time() < deadline:
            command_state = tenant.get_device_command(
                tenant_id=str(tenant_id),
                command_id=command_id,
            )
            if str(command_state.get("status") or "").strip().lower() in terminal:
                break
            time.sleep(5)

        command_status = str(command_state.get("status") or "").strip().lower()
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="agent.command.result",
            signal_value=command_state,
            signal_level="info" if command_status == "succeeded" else "fail",
            source="agent",
        )
        if command_status != "succeeded":
            failed_signals.append("agent.command.result")

        matched_apply: dict[str, Any] | None = None
        matched_item: dict[str, Any] | None = None
        runs = tenant.list_device_runs(device_id=device_id, limit=30, offset=0)
        for run in runs.get("items") or []:
            if not isinstance(run, dict):
                continue
            started = _iso_to_dt(run.get("started_at"))
            if started and started < trigger_created_at:
                continue
            run_kind = str((run.get("summary") or {}).get("run_kind") or "").strip().lower()
            if run_kind != "apply":
                continue
            run_id = str(run.get("id") or "").strip()
            if not run_id:
                continue
            detail = tenant.get_run(run_id=run_id)
            item = _find_run_item_for_package(detail, target.package_id)
            if item:
                matched_apply = detail
                matched_item = item
                break

        if not matched_apply or not matched_item:
            failed_signals.append("agent.run.item")
            _signal(
                cp,
                item_id=item_id,
                version=version,
                signal_key="agent.run.item",
                signal_value={
                    "error": "no matching winget.package run item found after trigger",
                    "package_id": target.package_id,
                },
                signal_level="fail",
                source="agent",
            )
            detected = False
            detected_version = None
            local_evidence = collect_local_install_evidence(
                package_id=target.package_id,
                source=target.source,
                display_hint=str(item_detail.get("name") or "").strip() or None,
            )
            if bool(local_evidence.get("stale_registration_detected")):
                failed_signals.append("local.install.evidence")
            _signal(
                cp,
                item_id=item_id,
                version=version,
                signal_key="local.install.evidence",
                signal_value=local_evidence,
                signal_level="fail"
                if local_evidence.get("stale_registration_detected")
                else "info",
            )
            decision = build_decision(
                install_exit_code=1,
                detected=detected,
                detected_version=detected_version,
                expected_version=target.expected_version,
                failed_signals=failed_signals,
            )
            summary = {
                "required_checks_passed": decision.ready_for_validation_decision,
                "recommendation": "ready_for_validation_decision"
                if decision.ready_for_validation_decision
                else "not_ready",
                "blocking_reasons": decision.blocking_reasons,
                "notes": "agent-driven validation missing run item evidence",
                "correlation_id": correlation_id,
            }
            _signal(
                cp,
                item_id=item_id,
                version=version,
                signal_key="validation.summary",
                signal_value=summary,
                signal_level="fail",
            )
            payload = {
                "started_at": now,
                "item_id": item_id,
                "version": version,
                "target": asdict(target),
                "decision": asdict(decision),
                "agent_driven": True,
                "command": command_state,
                "matched_run": matched_apply,
                "matched_run_item": matched_item,
                "local_evidence": local_evidence,
                "correlation_id": correlation_id,
            }
            payload["artifact_path"] = _persist_run_artifact(correlation_id, payload)
            return payload

        item_evidence = (
            matched_item.get("evidence") if isinstance(matched_item.get("evidence"), dict) else {}
        )
        detect_ev = (
            item_evidence.get("detect") if isinstance(item_evidence.get("detect"), dict) else {}
        )
        validate_ev = (
            item_evidence.get("validate") if isinstance(item_evidence.get("validate"), dict) else {}
        )
        installed_after = bool(validate_ev.get("installed", matched_item.get("compliant_after")))
        installed_version = (
            str(validate_ev.get("version") or detect_ev.get("version") or "").strip() or None
        )
        local_evidence = collect_local_install_evidence(
            package_id=target.package_id,
            source=target.source,
            display_hint=str(item_detail.get("name") or "").strip() or None,
        )
        local_stale = bool(local_evidence.get("stale_registration_detected"))
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="agent.run.result",
            signal_value={
                "run_id": matched_apply.get("id"),
                "run_status": matched_apply.get("status"),
                "run_summary": matched_apply.get("summary"),
                "run_item": matched_item,
            },
            signal_level="info"
            if str(matched_apply.get("status") or "").strip().lower() == "succeeded"
            else "fail",
            source="agent",
        )
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="local.install.evidence",
            signal_value=local_evidence,
            signal_level="fail" if local_stale else "info",
        )
        if str(matched_apply.get("status") or "").strip().lower() != "succeeded":
            failed_signals.append("agent.run.result")
        if not installed_after:
            failed_signals.append("agent.run.item")
        if local_stale:
            failed_signals.append("local.install.evidence")

        decision = build_decision(
            install_exit_code=0
            if str(matched_apply.get("status") or "").strip().lower() == "succeeded"
            else 1,
            detected=installed_after,
            detected_version=installed_version,
            expected_version=target.expected_version,
            failed_signals=failed_signals,
        )
        summary = {
            "required_checks_passed": decision.ready_for_validation_decision,
            "recommendation": "ready_for_validation_decision"
            if decision.ready_for_validation_decision
            else "not_ready",
            "blocking_reasons": decision.blocking_reasons,
            "notes": "status not auto-updated by validator; operator should decide final validation status",
            "correlation_id": correlation_id,
        }
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="validation.summary",
            signal_value=summary,
            signal_level="info" if decision.ready_for_validation_decision else "fail",
        )
        payload = {
            "started_at": now,
            "item_id": item_id,
            "version": version,
            "target": asdict(target),
            "decision": asdict(decision),
            "agent_driven": True,
            "command": command_state,
            "run": {
                "id": matched_apply.get("id"),
                "status": matched_apply.get("status"),
                "summary": matched_apply.get("summary"),
            },
            "run_item": matched_item,
            "detect": {"detected": installed_after, "installed_version": installed_version},
            "local_evidence": local_evidence,
            "correlation_id": correlation_id,
        }
        payload["artifact_path"] = _persist_run_artifact(correlation_id, payload)
        return payload

    if not skip_preclean:
        preclean = uninstall_with_registry_fallback(
            package_id=target.package_id,
            source=target.source,
            timeout_seconds=300,
            display_hint=str(item_detail.get("name") or "").strip() or None,
        )
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="validation.preclean.uninstall",
            signal_value=preclean,
            signal_level="info" if preclean.get("success") else "warn",
        )

    install_res = install(
        package_id=target.package_id,
        source=target.source,
        expected_version=target.expected_version,
        timeout_seconds=1800,
    )
    _signal(
        cp,
        item_id=item_id,
        version=version,
        signal_key="winget.install.command",
        signal_value={
            "command": install_res.command,
            "package_id": target.package_id,
            "source": target.source,
            "expected_version": target.expected_version,
        },
        signal_level="info",
    )
    _signal(
        cp,
        item_id=item_id,
        version=version,
        signal_key="winget.install.result",
        signal_value={
            "exit_code": install_res.exit_code,
            "duration_ms": install_res.duration_ms,
            "stdout_tail": truncate(install_res.stdout),
            "stderr_tail": truncate(install_res.stderr),
        },
        signal_level="info" if install_res.exit_code == 0 else "fail",
    )
    if install_res.exit_code != 0:
        failed_signals.append("winget.install.result")

    detect_res = detect(package_id=target.package_id, source=target.source, timeout_seconds=300)
    detected = detect_res.exit_code == 0 and is_detected(detect_res.stdout, target.package_id)
    detected_version = parse_detected_version(detect_res.stdout, target.package_id)
    _signal(
        cp,
        item_id=item_id,
        version=version,
        signal_key="winget.detect.result",
        signal_value={
            "detected": detected,
            "installed_version": detected_version,
            "query_method": "winget list --id",
            "exit_code": detect_res.exit_code,
            "stdout_tail": truncate(detect_res.stdout),
            "stderr_tail": truncate(detect_res.stderr),
        },
        signal_level="info" if detected else "fail",
    )
    if not detected:
        failed_signals.append("winget.detect.result")

    local_evidence = collect_local_install_evidence(
        package_id=target.package_id,
        source=target.source,
        display_hint=str(item_detail.get("name") or "").strip() or None,
        detect_result=detect_res,
    )
    local_stale = bool(local_evidence.get("stale_registration_detected"))
    _signal(
        cp,
        item_id=item_id,
        version=version,
        signal_key="local.install.evidence",
        signal_value=local_evidence,
        signal_level="fail" if local_stale else "info",
    )
    if local_stale:
        failed_signals.append("local.install.evidence")

    reboot_required = install_res.exit_code in {3010, 1641}
    _signal(
        cp,
        item_id=item_id,
        version=version,
        signal_key="system.reboot.required",
        signal_value={"required": reboot_required, "source": "install_exit_code"},
        signal_level="warn" if reboot_required else "info",
    )

    cleanup_result: dict[str, Any] | None = None
    if not keep_installed:
        un = uninstall(package_id=target.package_id, source=target.source, timeout_seconds=300)
        cleanup_result = {
            "exit_code": un.exit_code,
            "duration_ms": un.duration_ms,
            "stdout_tail": truncate(un.stdout),
            "stderr_tail": truncate(un.stderr),
        }
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="winget.uninstall.result",
            signal_value=cleanup_result,
            signal_level="info" if un.exit_code == 0 else "warn",
        )
        _signal(
            cp,
            item_id=item_id,
            version=version,
            signal_key="validation.cleanup.result",
            signal_value={
                "kept_installed": False,
                "success": un.exit_code == 0,
                "details": cleanup_result,
            },
            signal_level="info" if un.exit_code == 0 else "warn",
        )

    decision = build_decision(
        install_exit_code=install_res.exit_code,
        detected=detected,
        detected_version=detected_version,
        expected_version=target.expected_version,
        failed_signals=failed_signals,
    )
    summary = {
        "required_checks_passed": decision.ready_for_validation_decision,
        "recommendation": "ready_for_validation_decision"
        if decision.ready_for_validation_decision
        else "not_ready",
        "blocking_reasons": decision.blocking_reasons,
        "notes": "status not auto-updated by validator; operator should decide final validation status",
        "correlation_id": correlation_id,
    }
    _signal(
        cp,
        item_id=item_id,
        version=version,
        signal_key="validation.summary",
        signal_value=summary,
        signal_level="info" if decision.ready_for_validation_decision else "fail",
    )

    payload = {
        "started_at": now,
        "item_id": item_id,
        "version": version,
        "target": asdict(target),
        "decision": asdict(decision),
        "install": {
            "exit_code": install_res.exit_code,
            "duration_ms": install_res.duration_ms,
        },
        "detect": {"detected": detected, "installed_version": detected_version},
        "local_evidence": local_evidence,
        "cleanup": cleanup_result,
        "correlation_id": correlation_id,
    }
    payload["artifact_path"] = _persist_run_artifact(correlation_id, payload)
    return payload


def verify_receivers(
    *,
    item_id: str,
    version: str,
    tenants: list[tuple[str, str]],
) -> dict[str, Any]:
    outcomes: list[dict[str, Any]] = []
    for base_url, admin_key in tenants:
        client = TenantClient(base_url=base_url, admin_key=admin_key)
        try:
            status_before = client.feed_status()
            sync = client.feed_sync_now()
            item = client.software_item(item_id)
            item_body = item.get("item") if isinstance(item.get("item"), dict) else item
            latest = (
                item_body.get("latest_published_version") if isinstance(item_body, dict) else {}
            )
            latest_version = latest.get("version") if isinstance(latest, dict) else None
            outcomes.append(
                {
                    "tenant_base_url": base_url,
                    "ok": True,
                    "status_before": status_before,
                    "sync_now": sync,
                    "item_found": bool(item_body),
                    "latest_published_version": latest_version,
                    "version_matches": str(latest_version) == version,
                }
            )
        except ApiError as exc:
            outcomes.append({"tenant_base_url": base_url, "ok": False, "error": str(exc)})
    return {"item_id": item_id, "version": version, "tenants": outcomes}


def _matches_entry(item: dict[str, Any], entry: CatalogEntry) -> bool:
    name_matches = str(item.get("name") or "").strip().lower() == entry.display_name.strip().lower()
    versions = item.get("versions") or []
    for version_entry in versions:
        if str(version_entry.get("wingetId") or "").strip().lower() == entry.winget_id.lower():
            return True
    return name_matches


def _find_existing_item(items: list[dict[str, Any]], entry: CatalogEntry) -> dict[str, Any] | None:
    for item in items:
        if _matches_entry(item, entry):
            return item
    return None


def _resolved_version_for_entry(item: dict[str, Any], entry: CatalogEntry) -> str:
    if entry.version.lower() != "latest":
        return entry.version
    latest = str(item.get("latestVersion") or "").strip()
    if latest:
        return latest
    versions = item.get("versions") or []
    if versions:
        return str(versions[0].get("version") or "latest")
    return "latest"


def seed_catalog(
    *,
    cp_base_url: str,
    cp_admin_key: str,
    catalog_path: str,
    dry_run: bool,
) -> dict[str, Any]:
    cp = ControlPlaneClient(base_url=cp_base_url, admin_key=cp_admin_key)
    entries = load_catalog(catalog_path)
    existing = cp.list_software_items()
    results: list[dict[str, Any]] = []
    for entry in entries:
        exists = package_exists(package_id=entry.winget_id, timeout_seconds=120)
        package_ok = exists.exit_code == 0
        planned: dict[str, Any] = {
            "display_name": entry.display_name,
            "winget_id": entry.winget_id,
            "id_check": "ok" if package_ok else "pending_id_fix",
            "id_check_exit_code": exists.exit_code,
            "id_check_stdout_tail": truncate(exists.stdout, limit=600),
        }
        if not package_ok:
            results.append(planned)
            continue

        existing_item = _find_existing_item(existing, entry)
        if existing_item is None:
            planned["action"] = "create_item"
            if not dry_run:
                created = cp.create_software_item(
                    name=entry.display_name,
                    support_tier=entry.support_tier,
                    description=entry.notes,
                    tags=["phase1", "business", "catalog"],
                    version=entry.version,
                    status=entry.status,
                    source_type=entry.source,
                    winget_id=entry.winget_id,
                    definition_json=entry.definition_json(),
                )
                existing.append(created)
                planned["item_id"] = created.get("id")
            results.append(planned)
            continue

        planned["item_id"] = existing_item.get("id")
        versions = existing_item.get("versions") or []
        if entry.version.lower() == "latest":
            planned["action"] = "noop_exists"
            results.append(planned)
            continue
        has_version = any(str(v.get("version")) == entry.version for v in versions)
        if has_version:
            planned["action"] = "noop_exists"
            results.append(planned)
            continue

        planned["action"] = "create_version"
        if not dry_run:
            updated = cp.create_software_version(
                item_id=str(existing_item.get("id")),
                version=entry.version,
                status=entry.status,
                source_type=entry.source,
                winget_id=entry.winget_id,
                definition_json=entry.definition_json(),
            )
            planned["item_id"] = updated.get("id")
        results.append(planned)
    return {"catalog_path": catalog_path, "dry_run": dry_run, "results": results}


def validate_catalog(
    *,
    cp_base_url: str,
    cp_admin_key: str,
    catalog_path: str,
    dry_run: bool,
    only_priority: str | None,
    only_category: str | None,
    keep_installed: bool,
    skip_preclean: bool,
    agent_driven: bool = False,
    tenant_base_url: str | None = None,
    tenant_admin_key: str | None = None,
    tenant_id: str | None = None,
    device_key: str | None = None,
    clear_assignments: bool = False,
    agent_timeout_seconds: int = 900,
) -> dict[str, Any]:
    cp = ControlPlaneClient(base_url=cp_base_url, admin_key=cp_admin_key)
    entries = load_catalog(catalog_path)
    existing = cp.list_software_items()
    results: list[dict[str, Any]] = []
    for entry in entries:
        if only_priority and entry.priority.upper() != only_priority.upper():
            continue
        if only_category and entry.category.lower() != only_category.lower():
            continue
        item = _find_existing_item(existing, entry)
        if item is None:
            results.append(
                {
                    "display_name": entry.display_name,
                    "winget_id": entry.winget_id,
                    "status": "missing_library_item",
                }
            )
            continue
        run_payload = {
            "display_name": entry.display_name,
            "item_id": item.get("id"),
            "version": _resolved_version_for_entry(item, entry),
            "validation_profile": entry.validation_profile,
        }
        if dry_run:
            run_payload["status"] = "planned"
            results.append(run_payload)
            continue
        try:
            run = validate_winget(
                cp_base_url=cp_base_url,
                cp_admin_key=cp_admin_key,
                item_id=str(item.get("id")),
                version=str(run_payload["version"]),
                validation_profile=entry.validation_profile,
                keep_installed=keep_installed,
                skip_preclean=skip_preclean,
                agent_driven=agent_driven,
                tenant_base_url=tenant_base_url,
                tenant_admin_key=tenant_admin_key,
                tenant_id=tenant_id,
                device_key=device_key,
                clear_assignments=clear_assignments,
                agent_timeout_seconds=agent_timeout_seconds,
            )
            run_payload["status"] = "completed"
            run_payload["result"] = run
        except Exception as exc:  # pragma: no cover - execution/runtime dependent
            run_payload["status"] = "failed"
            run_payload["error"] = str(exc)
        results.append(run_payload)
    return {
        "catalog_path": catalog_path,
        "dry_run": dry_run,
        "only_priority": only_priority,
        "only_category": only_category,
        "results": results,
    }


def catalog_status(
    *,
    cp_base_url: str,
    cp_admin_key: str,
    catalog_path: str,
) -> dict[str, Any]:
    cp = ControlPlaneClient(base_url=cp_base_url, admin_key=cp_admin_key)
    entries = load_catalog(catalog_path)
    existing = cp.list_software_items()
    results: list[dict[str, Any]] = []
    for entry in entries:
        item = _find_existing_item(existing, entry)
        if item is None:
            results.append(
                {
                    "display_name": entry.display_name,
                    "winget_id": entry.winget_id,
                    "status": "missing_library_item",
                }
            )
            continue
        resolved_version = _resolved_version_for_entry(item, entry)
        validation = cp.get_software_validation(
            item_id=str(item.get("id")),
            version=resolved_version,
        )
        results.append(
            {
                "display_name": entry.display_name,
                "item_id": item.get("id"),
                "version": resolved_version,
                "validation_status": validation.get("status"),
                "evidence_count": len(validation.get("evidence") or []),
                "updated_at": validation.get("updatedAt"),
            }
        )
    return {"catalog_path": catalog_path, "results": results}
