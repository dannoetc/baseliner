from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timezone
from typing import Any, Iterable

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from baseliner_server.core.policy_hash import compute_effective_policy_hash
from baseliner_server.db.models import (
    Device,
    DeviceGroup,
    DeviceGroupMembership,
    Policy,
    PolicyAssignment,
)
from baseliner_server.services.software_library_resolution import expand_software_library_resource

AGENT_SETTINGS_RESOURCE_TYPE = "baseliner.agent.settings"
AGENT_SETTINGS_ALLOWED_KEYS: set[str] = {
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


@dataclass(frozen=True)
class PolicySnapshot:
    mode: str
    policy: dict[str, Any]
    meta: dict[str, Any]


def _as_uuid(value: object) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    if isinstance(value, str):
        return uuid.UUID(value)
    raise TypeError(f"Expected UUID or str UUID, got {type(value)!r}")


def _resource_key(res: dict[str, Any]) -> tuple[str, str] | None:
    """
    Canonical de-dupe key for a resource.

    Default: (type, id)

    Special-case winget.package:
      - de-dupe by winget catalog identifier when present (package_id / packageId / wingetId),
        because different policies may use different stable ids for the same package.
    """
    rtype = (res.get("type") or "").strip().lower()
    if not rtype:
        return None

    # winget.package: prefer catalog id for identity
    if rtype == "winget.package":
        for k in ("package_id", "packageId", "winget_id", "wingetId", "package"):
            v = res.get(k)
            if isinstance(v, str) and v.strip():
                return (rtype, v.strip().lower())

    rid = (res.get("id") or "").strip()
    if not rid:
        return None
    return (rtype, rid.lower())


def _iter_resources(doc: dict[str, Any] | None) -> Iterable[dict[str, Any]]:
    if not doc:
        return []
    resources = doc.get("resources") or []
    if not isinstance(resources, list):
        return []
    # only pass through dict-like resources
    return [r for r in resources if isinstance(r, dict)]


def compile_effective_policy(db: Session, device: Device | str | uuid.UUID) -> PolicySnapshot:
    """Compile effective policy for a device based on active assignments.

    Priority semantics:
      - Higher numeric priority wins.
      - We apply policies in descending priority order and "first writer wins" per (type,id).
      - Device-targeted assignments win over group-targeted assignments at the same priority.
      - If priority + target type tie, most-recent updated_at (or created_at) wins.

    Mode semantics:
      - "audit" only if *all* included assignments are audit
      - otherwise "enforce"

    Software Library integration:
      - resources of type "software.library_item" are expanded into concrete agent resources
        (winget.package or script.powershell) during compilation.
    """
    # Accept either a Device object or a device id
    if isinstance(device, Device):
        device_id = _as_uuid(str(device.id))
        device_key = device.device_key
        tenant_id = getattr(device, "tenant_id", None)
    else:
        device_id = _as_uuid(device)
        dev = db.get(Device, device_id)
        device_key = dev.device_key if dev else None
        tenant_id = getattr(dev, "tenant_id", None) if dev else None

    # Deterministic ordering is critical for operator trust:
    #   1) priority DESC (higher wins)
    #   2) device assignments before group assignments
    #   3) assignment updated_at DESC (fallback created_at DESC)
    #   4) assignment id DESC
    group_name_by_id: dict[str, str] = {}
    group_ids: list[uuid.UUID] = []
    if tenant_id is not None:
        g_rows = db.execute(
            select(DeviceGroupMembership.group_id, DeviceGroup.name)
            .join(DeviceGroup, DeviceGroup.id == DeviceGroupMembership.group_id)
            .where(
                DeviceGroupMembership.device_id == device_id,
                DeviceGroupMembership.tenant_id == tenant_id,
                DeviceGroupMembership.matched.is_(True),
                DeviceGroup.tenant_id == tenant_id,
                DeviceGroup.is_active.is_(True),
            )
        ).all()
        group_ids = [r[0] for r in g_rows if r[0] is not None]
        group_name_by_id = {str(r[0]): r[1] for r in g_rows if r[0] is not None and r[1]}

    assignment_target_clause = (
        or_(PolicyAssignment.device_id == device_id, PolicyAssignment.group_id.in_(group_ids))
        if group_ids
        else (PolicyAssignment.device_id == device_id)
    )

    stmt = (
        select(PolicyAssignment, Policy)
        .join(Policy, Policy.id == PolicyAssignment.policy_id)
        .where(
            assignment_target_clause,
            PolicyAssignment.active.is_(True),
            Policy.is_active.is_(True),
            (PolicyAssignment.tenant_id == tenant_id) if tenant_id is not None else True,
            (Policy.tenant_id == tenant_id) if tenant_id is not None else True,
        )
    )

    rows = db.execute(stmt).all()

    def _ts_epoch(ts) -> float:
        # Normalize timestamps to UTC to avoid local-time skew with naive datetimes (SQLite).
        if ts is None:
            return 0.0
        if ts.tzinfo is None:
            return ts.replace(tzinfo=timezone.utc).timestamp()
        return ts.astimezone(timezone.utc).timestamp()

    def _sort_key(row: tuple[PolicyAssignment, Policy]) -> tuple[int, int, float, int]:
        assignment, _ = row
        ts_epoch = max(_ts_epoch(assignment.updated_at), _ts_epoch(assignment.created_at))
        device_first = 0 if assignment.device_id is not None else 1
        return (
            -assignment.priority,
            device_first,
            -ts_epoch,
            -assignment.id.int,
        )

    rows.sort(key=_sort_key)

    # No assignments => empty effective policy
    if not rows:
        policy_doc: dict[str, Any] = {"resources": []}
        assignment_sources: list[dict[str, Any]] = []
        agent_settings: dict[str, Any] = {}
        mode = "enforce"
        effective_hash = compute_effective_policy_hash(
            policy_id=None,
            policy_name=None,
            schema_version=None,
            mode=mode,
            document=policy_doc,
            sources=assignment_sources,
            agent_settings=agent_settings,
        )
        return PolicySnapshot(
            mode=mode,
            policy=policy_doc,
            meta={
                "device_id": str(device_id),
                "device_key": device_key,
                "assignments": 0,
                "sources": assignment_sources,
                "effective_hash": effective_hash,
                "agent_settings": agent_settings,
                "agent_settings_meta": {"sources": [], "conflicts": []},
                "compile": {
                    "merge": {
                        "priority": "higher numeric priority wins (processed first)",
                        "tie_breakers": [
                            "device assignments before group assignments",
                            "assignment.updated_at desc",
                            "assignment.id desc",
                        ],
                        "dedupe": "first-wins per resource key (type,id); winget.package de-duped by catalog id when present",
                        "mode": "audit only if all active assignments are audit; otherwise enforce",
                    },
                    "assignments": [],
                    "resources": [],
                    "resources_index": {},
                    "conflicts": [],
                    "expansions": [],
                    "errors": [],
                },
            },
        )

    # Compute effective mode
    modes = [a.mode for (a, _p) in rows if a and a.mode]
    mode = "audit" if modes and all(m == "audit" for m in modes) else "enforce"

    # Merge resources (first-wins by deterministic assignment ordering)
    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    agent_settings = {}

    sources: list[dict[str, Any]] = []
    compile_assignments: list[dict[str, Any]] = []
    # Operator-facing compile metadata.
    # Prefer list-based structures for UIs/CLIs, but keep an index for convenience.
    compile_resources: list[dict[str, Any]] = []
    compile_resources_index: dict[str, dict[str, Any]] = {}
    compile_conflicts: list[dict[str, Any]] = []
    compile_expansions: list[dict[str, Any]] = []
    compile_errors: list[dict[str, Any]] = []
    agent_settings_sources: list[dict[str, Any]] = []
    agent_settings_conflicts: list[dict[str, Any]] = []

    def _key_str(key: tuple[str, str]) -> str:
        # Human-friendly canonical key used by compile metadata.
        return f"{key[0]}:{key[1]}"

    for a, p in rows:
        target_type = "device" if a.device_id is not None else "device_group"
        src = {
            "assignment_id": str(a.id),
            "created_at": a.created_at,
            "policy_id": str(p.id),
            "policy_name": p.name,
            "priority": int(a.priority),
            "assignment_mode": a.mode,
            "schema_version": p.schema_version,
            "target_type": target_type,
            "device_id": str(a.device_id) if a.device_id is not None else None,
            "device_key": (
                a.device.device_key
                if a.device_id is not None and getattr(a, "device", None) is not None
                else None
            ),
            "group_id": str(a.group_id) if a.group_id is not None else None,
            "group_name": group_name_by_id.get(str(a.group_id)) if a.group_id is not None else None,
        }
        sources.append({k: v for k, v in src.items() if k != "assignment_id" and k != "created_at"})
        compile_assignments.append(src)

        for res in _iter_resources(p.document):
            expanded_resources = [res]
            expansion_meta = None
            expansion_errors: list[str] = []

            if tenant_id is not None:
                expanded_resources, expansion_meta, expansion_errors = (
                    expand_software_library_resource(db, tenant_id=tenant_id, resource=res)
                )

            if expansion_meta is not None:
                compile_expansions.append({"source": src, **expansion_meta})
            if expansion_errors:
                compile_errors.append({"source": src, "resource": res, "errors": expansion_errors})

            for effective_res in expanded_resources:
                if (
                    str(effective_res.get("type") or "").strip().lower()
                    == AGENT_SETTINGS_RESOURCE_TYPE
                ):
                    settings_payload = effective_res.get("settings")
                    if not isinstance(settings_payload, dict):
                        settings_payload = {}
                    for raw_key, value in settings_payload.items():
                        key_name = str(raw_key or "").strip()
                        if not key_name or key_name not in AGENT_SETTINGS_ALLOWED_KEYS:
                            continue
                        if key_name in agent_settings:
                            kept_source = next(
                                (
                                    item.get("source")
                                    for item in agent_settings_sources
                                    if item.get("key") == key_name
                                ),
                                None,
                            )
                            agent_settings_conflicts.append(
                                {
                                    "key": key_name,
                                    "kept_source": kept_source,
                                    "dropped_source": src,
                                    "reason": "first-wins (assignment precedence)",
                                }
                            )
                            continue
                        agent_settings[key_name] = value
                        agent_settings_sources.append(
                            {"key": key_name, "value": value, "source": src}
                        )
                    continue

                key = _resource_key(effective_res)
                if key is None:
                    # Keep "weird" resources rather than silently dropping them.
                    merged.append(effective_res)
                    continue

                ks = _key_str(key)
                if key in seen:
                    # Record conflict against the existing winner.
                    winner = compile_resources_index.get(ks) or {}
                    winner_source = winner.get("source")
                    loser = {
                        "source": src,
                        "resource": {"type": key[0], "id": key[1]},
                    }
                    compile_conflicts.append(
                        {
                            "key": {"type": key[0], "id": key[1]},
                            "key_str": ks,
                            "decision": "kept_existing",
                            "winner": winner_source,
                            "loser": src,
                            "reason": "first-wins (ordered by priority, created_at, assignment_id)",
                        }
                    )
                    # Also keep a per-resource override trail.
                    winner_overrides = winner.setdefault("overrides", [])
                    winner_overrides.append(loser)
                    compile_resources_index[ks] = winner
                    continue

                seen.add(key)
                merged.append(effective_res)
                entry = {
                    "key": {"type": key[0], "id": key[1]},
                    "key_str": ks,
                    # Include the effective resource as compiled (useful for UI/CLI inspection).
                    "effective_resource": effective_res,
                    "source": src,
                    "overrides": [],
                }
                compile_resources.append(entry)
                compile_resources_index[ks] = entry

    policy_doc = {"resources": merged}

    effective_hash = compute_effective_policy_hash(
        policy_id=None,
        policy_name="effective",
        schema_version=None,
        mode=mode,
        document=policy_doc,
        sources=sources,
        agent_settings=agent_settings,
    )

    return PolicySnapshot(
        mode=mode,
        policy=policy_doc,
        meta={
            "device_id": str(device_id),
            "device_key": device_key,
            "assignments": len(rows),
            "sources": sources,
            "effective_hash": effective_hash,
            "agent_settings": agent_settings,
            "agent_settings_meta": {
                "sources": agent_settings_sources,
                "conflicts": agent_settings_conflicts,
            },
            "compile": {
                "merge": {
                    "priority": "higher numeric priority wins (processed first)",
                    "tie_breakers": [
                        "device assignments before group assignments",
                        "assignment.updated_at desc",
                        "assignment.id desc",
                    ],
                    "dedupe": "first-wins per resource key (type,id); winget.package de-duped by catalog id when present",
                    "mode": "audit only if all active assignments are audit; otherwise enforce",
                },
                "assignments": compile_assignments,
                "resources": compile_resources,
                "resources_index": compile_resources_index,
                "conflicts": compile_conflicts,
                "expansions": compile_expansions,
                "errors": compile_errors,
            },
        },
    )
