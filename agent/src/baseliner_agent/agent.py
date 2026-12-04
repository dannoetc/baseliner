from __future__ import annotations

import hashlib
import json
import platform
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .agent_health import write_health
from .engine import PolicyEngine
from .http_client import ApiClient, LogFn
from .local_logging import log_event, new_run_log_path, prune_run_logs
from .reporting import (
    delete_queued,
    iter_queued_reports,
    prune_queue,
    queue_limits,
    queue_report,
    queue_snapshot,
    queue_warning_config,
    utcnow_iso,
)
from .resources import default_handlers
from .state import AgentState

_DEFAULT_DRIFT_SWEEP_INTERVAL_SECONDS = 86400
_MIN_DRIFT_SWEEP_INTERVAL_SECONDS = 300
_MAX_DRIFT_SWEEP_INTERVAL_SECONDS = 604800


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _supported_resource_types() -> list[str]:
    return sorted(default_handlers().keys())


def _device_facts() -> dict[str, Any]:
    return {
        "hostname": socket.gethostname(),
        "os": "windows",
        "os_version": platform.version(),
        "arch": platform.machine(),
    }


def _http_log_fn(run_log, local_run_id: str | None) -> LogFn | None:
    if run_log is None:
        return None

    def _log(event: dict[str, Any]) -> None:
        payload = {
            "ts": utcnow_iso(),
            "local_run_id": local_run_id,
            "correlation_id": local_run_id,
            **event,
        }
        payload.setdefault("level", "info")
        log_event(run_log, payload)

    return _log


def _offline_report(*, state: AgentState, started: str, ended: str, error: str) -> dict[str, Any]:
    return {
        "started_at": started,
        "ended_at": ended,
        "status": "failed",
        "run_kind": "apply",
        "agent_version": state.agent_version,
        "supported_resource_types": _supported_resource_types(),
        "effective_policy_hash": "",
        "policy_snapshot": {
            "policy_id": None,
            "policy_name": None,
            "effective_policy_hash": "",
        },
        "summary": {
            "itemsTotal": 0,
            "ok": 0,
            "failed": 0,
            "observed_state_hash": "",
            "reason": "policy_fetch_failed",
            "error": error,
        },
        "items": [],
        "logs": [
            {
                "ts": ended,
                "level": "error",
                "message": "Failed to fetch policy; server unreachable",
                "data": {"error": error},
            },
        ],
    }


def _emit_queue_slo_signals(*, state_dir: str, run_log: Path, local_run_id: str) -> None:
    try:
        snapshot = queue_snapshot(state_dir)
        cfg = queue_warning_config()
        depth = int(snapshot.get("depth") or 0)
        oldest = snapshot.get("oldest_age_seconds")
        warn_depth = int(cfg.get("warn_depth") or 0)
        warn_oldest = int(cfg.get("warn_oldest_seconds") or 0)

        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "queue_slo_snapshot",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "queue_depth": depth,
                "queue_oldest_age_seconds": oldest,
                "warn_depth": warn_depth,
                "warn_oldest_seconds": warn_oldest,
            },
        )

        over_depth = warn_depth > 0 and depth >= warn_depth
        over_age = warn_oldest > 0 and isinstance(oldest, int) and oldest >= warn_oldest
        if not (over_depth or over_age):
            return

        detail = {
            "queue_depth": depth,
            "queue_oldest_age_seconds": oldest,
            "warn_depth": warn_depth,
            "warn_oldest_seconds": warn_oldest,
            "over_depth": over_depth,
            "over_age": over_age,
        }
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "warning",
                "event": "queue_slo_threshold_exceeded",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                **detail,
            },
        )
        try:
            from . import windows_eventlog

            windows_eventlog.emit_warning(
                1402,
                "Report queue backlog warning",
                detail,
            )
        except Exception:
            pass
    except Exception:
        pass


def _write_health_safely(
    state_dir: str,
    *,
    state: AgentState,
    subsystem: str,
    run_log: Path | None = None,
    local_run_id: str | None = None,
) -> None:
    try:
        write_health(state_dir, state=state)
        subsystem_status = getattr(state, "subsystem_status", {})
        status = subsystem_status.get(subsystem) if isinstance(subsystem_status, dict) else None
        if isinstance(status, dict) and status.get("status") == "error":
            _clear_subsystem_error(state, subsystem)
            state.save(state_dir)
    except Exception as e:
        _record_subsystem_error(state, subsystem, e)
        if run_log is not None:
            log_event(
                run_log,
                {
                    "ts": utcnow_iso(),
                    "level": "warning",
                    "event": "health_write_failed",
                    "local_run_id": local_run_id,
                    "correlation_id": local_run_id,
                    "subsystem": subsystem,
                    "error": str(e),
                },
            )


def _record_subsystem_error(state: AgentState, subsystem: str, error: Exception | str) -> None:
    fn = getattr(state, "record_subsystem_error", None)
    if callable(fn):
        fn(subsystem, error)


def _clear_subsystem_error(state: AgentState, subsystem: str) -> None:
    fn = getattr(state, "clear_subsystem_error", None)
    if callable(fn):
        fn(subsystem)


def _canonical_policy_hash(pol: dict[str, Any]) -> str:
    payload = {
        "policy_id": pol.get("policy_id"),
        "policy_name": pol.get("policy_name"),
        "schema_version": pol.get("schema_version"),
        "mode": pol.get("mode"),
        "document": pol.get("document") or {},
        "sources": pol.get("sources") or [],
        "compile": pol.get("compile") or {},
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _extract_effective_policy_hash(pol: dict[str, Any]) -> str | None:
    for candidate in (
        pol.get("effectivePolicyHash"),
        pol.get("effective_policy_hash"),
        (pol.get("effectivePolicy") or {}).get("effectivePolicyHash"),
    ):
        if candidate is None:
            continue
        v = str(candidate).strip()
        if v:
            return v
    return None


def _normalize_etag(value: Any | None) -> str | None:
    if value is None:
        return None
    # requests/httpx may surface headers as a list in some edge cases; be defensive
    if isinstance(value, list | tuple):
        value = value[0] if value else None
    if value is None:
        return None
    v = str(value).strip()
    if not v:
        return None
    # strip weak validator prefix if present
    if v.startswith("W/"):
        v = v[2:].strip()
    return v


def _strong_etag_from_sha256(sha256: str) -> str:
    # RFC 9110: entity-tags are quoted strings
    return f'"{sha256}"'


def _parse_state_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_drift_sweep_interval_seconds(policy_settings: dict[str, Any]) -> int:
    raw = policy_settings.get("drift_sweep_interval_seconds")
    try:
        interval = int(raw) if raw is not None else _DEFAULT_DRIFT_SWEEP_INTERVAL_SECONDS
    except Exception:
        interval = _DEFAULT_DRIFT_SWEEP_INTERVAL_SECONDS
    return max(_MIN_DRIFT_SWEEP_INTERVAL_SECONDS, min(_MAX_DRIFT_SWEEP_INTERVAL_SECONDS, interval))


def _quick_run_decision(
    *,
    state: AgentState,
    policy_hash: str | None,
    force: bool,
    policy_settings: dict[str, Any],
    now: datetime,
) -> tuple[bool, list[str], int]:
    interval_seconds = _resolve_drift_sweep_interval_seconds(policy_settings)
    reasons: list[str] = []

    if force:
        reasons.append("forced_run")
    if not policy_hash:
        reasons.append("policy_hash_missing")
    if getattr(state, "force_full_sweep_pending", False):
        reasons.append("force_full_sweep_pending")
    if getattr(state, "drift_suspected", False):
        reasons.extend(getattr(state, "drift_reasons", []) or ["drift_suspected"])
    if not getattr(state, "last_observed_state_hash", None):
        reasons.append("observed_state_hash_missing")

    full_hash = getattr(state, "last_full_sweep_policy_hash", None)
    if policy_hash and full_hash != policy_hash:
        reasons.append("full_sweep_hash_mismatch")

    last_full_sweep_at = _parse_state_timestamp(getattr(state, "last_full_sweep_at", None))
    if last_full_sweep_at is None:
        reasons.append("full_sweep_missing")
    else:
        age_seconds = int((now - last_full_sweep_at).total_seconds())
        if age_seconds < 0 or age_seconds > interval_seconds:
            reasons.append("full_sweep_overdue")

    deduped: list[str] = []
    for reason in reasons:
        text = str(reason or "").strip()
        if text and text not in deduped:
            deduped.append(text)
    return len(deduped) == 0, deduped, interval_seconds


def _compute_observed_state_hash(items: list[dict[str, Any]]) -> str:
    fps: list[dict[str, Any]] = []

    for it in items:
        rtype = it.get("resource_type")
        rid = it.get("resource_id")
        ev = it.get("evidence") or {}

        fp: dict[str, Any] = {
            "resource_type": rtype,
            "resource_id": rid,
            "compliant_after": it.get("compliant_after"),
            "changed": bool(it.get("changed")),
        }

        detect = (ev.get("detect") or {}) if isinstance(ev, dict) else {}
        validate = (ev.get("validate") or {}) if isinstance(ev, dict) else {}

        if rtype == "winget.package":
            fp["installed"] = validate.get("installed", detect.get("installed"))
            fp["version"] = validate.get("version", detect.get("version"))
        elif rtype == "script.powershell":
            fp["exit_code"] = validate.get("exit_code", detect.get("exit_code"))
        else:
            # Use the structured result JSON from validate, falling back to detect
            # when validate was skipped (resource already compliant — fast path).
            obs = validate.get("result") if validate else None
            if obs is None and detect:
                obs = detect.get("result")
            fp["observed_result"] = obs

        fps.append(fp)

    fps_sorted = sorted(fps, key=lambda x: (str(x.get("resource_type")), str(x.get("resource_id"))))
    canonical = json.dumps(fps_sorted, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


_RESOURCE_STATE_MAX_ENTRIES = 500


def _presence_label(installed: Any) -> str:
    if installed is True:
        return "present"
    if installed is False:
        return "absent"
    return "unknown"


def _winget_resource_key(item: dict[str, Any]) -> str:
    rid = str(item.get("resource_id") or "").strip().lower()
    ev = _as_dict(item.get("evidence"))
    detect = _as_dict(ev.get("detect"))
    package_id = str(detect.get("requested_package_id") or "").strip().lower()
    return f"winget.package:{rid}:{package_id}"


def _compute_transition(
    from_presence: str, to_presence: str, from_version: str, to_version: str
) -> str:
    if from_presence == "unknown":
        return "no_change"
    if from_presence == "absent" and to_presence == "present":
        return "installed"
    if from_presence == "present" and to_presence == "absent":
        return "uninstalled"
    if from_presence == "present" and to_presence == "present":
        if from_version and to_version and from_version != to_version:
            return "upgraded"
    return "no_change"


def _state_fingerprint(presence: str, version: str, confidence_level: str) -> str:
    payload = {
        "presence": presence,
        "version": version,
        "confidence_level": confidence_level,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _apply_resource_transitions(
    *,
    state: AgentState,
    items: list[dict[str, Any]],
    logs: list[dict[str, Any]],
) -> dict[str, int]:
    index = (
        state.resource_state_index
        if isinstance(getattr(state, "resource_state_index", None), dict)
        else {}
    )
    now = utcnow_iso()
    transitions: dict[str, int] = {}
    seen_keys: set[str] = set()

    for item in items:
        rtype = str(item.get("resource_type") or "").strip()

        if rtype == "winget.package":
            evidence = _as_dict(item.get("evidence"))
            detect = _as_dict(evidence.get("detect"))
            validate = _as_dict(evidence.get("validate"))
            confidence = _as_dict(validate.get("confidence"))

            key = _winget_resource_key(item)
            if key == "winget.package::":
                continue

            to_presence = _presence_label(validate.get("installed", detect.get("installed")))
            to_version = str(validate.get("version") or detect.get("version") or "")
            confidence_level = str(confidence.get("level") or "unknown")
            to_fingerprint = _state_fingerprint(to_presence, to_version, confidence_level)

            previous = _as_dict(index.get(key))
            from_presence = str(previous.get("presence") or "unknown")
            from_version = str(previous.get("version") or "")

            event_type = _compute_transition(from_presence, to_presence, from_version, to_version)
            changed_by_agent = bool(item.get("changed"))
            if (
                event_type == "no_change"
                and previous
                and previous.get("fingerprint") != to_fingerprint
            ):
                event_type = "state_uncertain"

            transition = {
                "event_type": event_type,
                "from_presence": from_presence,
                "to_presence": to_presence,
                "from_version": from_version,
                "to_version": to_version,
                "changed_by_agent": changed_by_agent,
                "reason_codes": confidence.get("reasons")
                if isinstance(confidence.get("reasons"), list)
                else [],
                "observed_before": detect.get("result") if detect else None,
                "observed_after": validate.get("result") if validate else None,
            }
            evidence["transition"] = transition
            item["evidence"] = evidence

            if event_type != "no_change":
                transitions[event_type] = transitions.get(event_type, 0) + 1
                logs.append(
                    {
                        "ts": now,
                        "level": "info",
                        "message": "resource state transition",
                        "data": {
                            "resource_type": item.get("resource_type"),
                            "resource_id": item.get("resource_id"),
                            **transition,
                        },
                        "run_item_ordinal": item.get("ordinal"),
                    }
                )

            seen_keys.add(key)
            index[key] = {
                "resource_type": item.get("resource_type"),
                "resource_id": item.get("resource_id"),
                "package_id": detect.get("requested_package_id"),
                "presence": to_presence,
                "version": to_version,
                "confidence_level": confidence_level,
                "fingerprint": to_fingerprint,
                "last_seen_at": now,
            }

        elif rtype:
            # Generic compliance state tracking for all non-winget resource types.
            rid = str(item.get("resource_id") or "").strip()
            if not rid:
                continue
            key = f"{rtype}:{rid}"
            seen_keys.add(key)

            evidence = _as_dict(item.get("evidence"))
            detect = _as_dict(evidence.get("detect"))
            validate = _as_dict(evidence.get("validate"))

            compliant_after = item.get("compliant_after")
            if compliant_after is None:
                # Skip resources with indeterminate compliance (errored/unsupported).
                continue

            # Content-addressable fingerprint from observed state JSON.
            obs = validate.get("result") if validate else None
            if obs is None and detect:
                obs = detect.get("result")
            fp_raw = json.dumps(
                {"compliant": compliant_after, "result": obs},
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            )
            to_fingerprint = hashlib.sha256(fp_raw.encode("utf-8")).hexdigest()

            previous = _as_dict(index.get(key))
            prev_compliant = previous.get("compliant")
            changed_by_agent = bool(item.get("changed"))

            if not previous:
                event_type = "no_change"
            elif prev_compliant is True and not compliant_after:
                event_type = "drifted"
            elif prev_compliant is False and compliant_after:
                event_type = "remediated"
            elif previous.get("fingerprint") != to_fingerprint:
                event_type = "state_changed"
            else:
                event_type = "no_change"

            transition = {
                "event_type": event_type,
                "compliant_after": compliant_after,
                "changed_by_agent": changed_by_agent,
                "observed_before": detect.get("result") if detect else None,
                "observed_after": validate.get("result") if validate else None,
            }
            evidence["transition"] = transition
            item["evidence"] = evidence

            if event_type != "no_change":
                transitions[event_type] = transitions.get(event_type, 0) + 1
                logs.append(
                    {
                        "ts": now,
                        "level": "info",
                        "message": "resource state transition",
                        "data": {
                            "resource_type": rtype,
                            "resource_id": rid,
                            **transition,
                        },
                        "run_item_ordinal": item.get("ordinal"),
                    }
                )

            index[key] = {
                "resource_type": rtype,
                "resource_id": rid,
                "compliant": compliant_after,
                "fingerprint": to_fingerprint,
                "last_seen_at": now,
            }

    # Prune state index entries for resources no longer in the current policy.
    # This prevents unbounded growth when resources are removed from policy.
    stale_keys = set(index.keys()) - seen_keys
    for k in stale_keys:
        del index[k]

    # Keep state bounded by recency.
    if len(index) > _RESOURCE_STATE_MAX_ENTRIES:
        ordered = sorted(
            index.items(),
            key=lambda kv: str((kv[1] or {}).get("last_seen_at") or ""),
            reverse=True,
        )
        index = dict(ordered[:_RESOURCE_STATE_MAX_ENTRIES])

    state.resource_state_index = index
    return transitions


def _cache_suffix_for_server(server: str) -> str:
    normalized = str(server).strip().lower().rstrip("/")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


def _policy_cache_path(state_dir: str | Path, server: str) -> Path:
    suffix = _cache_suffix_for_server(server)
    return Path(state_dir) / f"policy_cache_{suffix}.json"


def _legacy_policy_cache_path(state_dir: str | Path) -> Path:
    return Path(state_dir) / "policy_cache.json"


def _swlib_script_cache_path(state_dir: str | Path, server: str) -> Path:
    suffix = _cache_suffix_for_server(server)
    return Path(state_dir) / f"swlib_script_cache_{suffix}.json"


def _legacy_swlib_script_cache_path(state_dir: str | Path) -> Path:
    return Path(state_dir) / "swlib_script_cache.json"


def _write_swlib_script_cache(state_dir: str | Path, server: str, cache: dict[str, Any]) -> None:
    path = _swlib_script_cache_path(state_dir, server)
    tmp = path.with_suffix(path.suffix + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(
        json.dumps(cache, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        encoding="utf-8",
    )
    tmp.replace(path)


def _load_swlib_script_cache(state_dir: str | Path, server: str) -> dict[str, Any]:
    path = _swlib_script_cache_path(state_dir, server)
    fallback_path = _legacy_swlib_script_cache_path(state_dir)
    chosen_path = path if path.exists() else fallback_path if fallback_path.exists() else None
    if chosen_path is None:
        return {}
    try:
        data = json.loads(chosen_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            if chosen_path == fallback_path:
                try:
                    _write_swlib_script_cache(state_dir, server, data)
                except Exception:
                    pass
            return data
    except Exception:
        return {}
    return {}


def _scriptlib_cache_path(state_dir: str | Path, server: str) -> Path:
    suffix = _cache_suffix_for_server(server)
    return Path(state_dir) / f"scriptlib_cache_{suffix}.json"


def _write_scriptlib_cache(state_dir: str | Path, server: str, cache: dict[str, Any]) -> None:
    path = _scriptlib_cache_path(state_dir, server)
    tmp = path.with_suffix(path.suffix + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(
        json.dumps(cache, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        encoding="utf-8",
    )
    tmp.replace(path)


def _load_scriptlib_cache(state_dir: str | Path, server: str) -> dict[str, Any]:
    path = _scriptlib_cache_path(state_dir, server)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        return {}
    return {}


def _write_policy_cache(state_dir: str | Path, server: str, policy: dict[str, Any]) -> None:
    path = _policy_cache_path(state_dir, server)
    tmp = path.with_suffix(path.suffix + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(
        json.dumps(policy, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        encoding="utf-8",
    )
    tmp.replace(path)


def _load_policy_cache(state_dir: str | Path, server: str) -> dict[str, Any] | None:
    path = _policy_cache_path(state_dir, server)
    fallback_path = _legacy_policy_cache_path(state_dir)
    chosen_path = path if path.exists() else fallback_path if fallback_path.exists() else None
    if chosen_path is None:
        return None
    try:
        data = json.loads(chosen_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            if chosen_path == fallback_path:
                try:
                    _write_policy_cache(state_dir, server, data)
                except Exception:
                    pass
            return data
    except Exception:
        return None
    return None


def _has_any_nonempty_str(d: dict[str, Any], *keys: str) -> bool:
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return True
    return False


def _hydrate_powershell_script_refs(
    resources: list[dict[str, Any]],
    *,
    state_dir: str | Path,
    server: str,
    client: ApiClient,
    run_log: Path,
    local_run_id: str,
    http_log_fn: LogFn | None,
) -> list[dict[str, Any]]:
    """Replace detect_ref/remediate_ref with inline scripts.

    Server-compiled policies can reference Software Library scripts by id to avoid
    embedding script bodies in policy JSON. The agent resolves these references
    just-in-time using device auth.
    """
    raw_cache = _load_swlib_script_cache(state_dir, server)
    cache_raw_entries = raw_cache.get("entries") if isinstance(raw_cache, dict) else None
    cache: dict[str, dict[str, Any]] = (
        {k: v for k, v in cache_raw_entries.items() if isinstance(v, dict)}
        if isinstance(cache_raw_entries, dict)
        else {}
    )
    cache_changed = False

    metrics = {
        "swlib_requests": 0,
        "swlib_fetched_200": 0,
        "swlib_cache_hit_304": 0,
        "swlib_cache_miss_304": 0,
        "swlib_errors": 0,
        "swlib_cache_entries": 0,
        "swlib_cache_changed": False,
    }

    def _prune_cache(limit: int = 100) -> None:
        nonlocal cache_changed, cache
        if len(cache) <= limit:
            return
        sorted_items = sorted(
            cache.items(),
            key=lambda kv: str(kv[1].get("updated_at") or ""),
        )
        for key, _ in sorted_items[:-limit]:
            cache.pop(key, None)
            cache_changed = True

    # Bound cache even if it was loaded huge.
    _prune_cache()

    raw_scriptlib_cache = _load_scriptlib_cache(state_dir, server)
    scriptlib_cache_entries = (
        raw_scriptlib_cache.get("entries") if isinstance(raw_scriptlib_cache, dict) else None
    )
    scriptlib_cache: dict[str, dict[str, Any]] = (
        {k: v for k, v in scriptlib_cache_entries.items() if isinstance(v, dict)}
        if isinstance(scriptlib_cache_entries, dict)
        else {}
    )
    scriptlib_cache_changed = False
    scriptlib_metrics = {
        "scriptlib_requests": 0,
        "scriptlib_fetched_200": 0,
        "scriptlib_cache_hit_304": 0,
        "scriptlib_cache_miss_304": 0,
        "scriptlib_errors": 0,
        "scriptlib_cache_entries": 0,
        "scriptlib_cache_changed": False,
    }

    def _prune_scriptlib_cache(limit: int = 200) -> None:
        nonlocal scriptlib_cache_changed, scriptlib_cache
        if len(scriptlib_cache) <= limit:
            return
        sorted_items = sorted(
            scriptlib_cache.items(),
            key=lambda kv: str(kv[1].get("updated_at") or ""),
        )
        for key, _ in sorted_items[:-limit]:
            scriptlib_cache.pop(key, None)
            scriptlib_cache_changed = True

    _prune_scriptlib_cache()

    def _fetch(item_id: str, kind: str, expected_sha256: str | None) -> str | None:
        nonlocal cache_changed
        key = f"{item_id}:{kind}"
        cached = cache.get(key)
        # If policy expects a sha256, but our cache doesn't match, treat as cache miss.
        if cached and expected_sha256:
            cached_sha = str(cached.get("sha256") or "").strip()
            if not cached_sha or cached_sha != expected_sha256:
                cache.pop(key, None)
                cache_changed = True
                cached = None
        extra_headers: dict[str, str] | None = None
        if cached and cached.get("etag"):
            extra_headers = {"If-None-Match": cached["etag"]}
        try:
            metrics["swlib_requests"] += 1
            resp = client.request_json(
                "GET",
                f"/api/v1/device/software-library/items/{item_id}/script?kind={kind}",
                retries=1,
                expected_statuses={200, 304},
                extra_headers=extra_headers,
                log_fn=http_log_fn,
                correlation_id=local_run_id,
            )

            # 304 = use cached content (agent-controlled cache, server sends no body).
            if resp.status_code == 304:
                if cached and cached.get("script"):
                    metrics["swlib_cache_hit_304"] += 1
                    return cached["script"]
                metrics["swlib_cache_miss_304"] += 1
                return None

            data = resp.data
            if isinstance(data, dict) and isinstance(data.get("script"), str):
                script = str(data["script"])
                sha_from_server = str(data.get("sha256") or "").strip()
                sha_actual = hashlib.sha256(script.encode("utf-8")).hexdigest()

                if sha_from_server and sha_from_server != sha_actual:
                    raise RuntimeError("swlib script sha256 mismatch (server vs content)")
                if expected_sha256 and expected_sha256 != sha_actual:
                    raise RuntimeError("swlib script sha256 mismatch (policy vs content)")

                etag = _normalize_etag(
                    resp.headers.get("etag") or resp.headers.get("ETag") or resp.headers.get("Etag")
                ) or _strong_etag_from_sha256(sha_actual)
                cache[key] = {
                    "script": script,
                    "sha256": sha_actual,
                    "etag": etag,
                    "updated_at": utcnow_iso(),
                }
                cache_changed = True
                metrics["swlib_fetched_200"] += 1
                _prune_cache()
                return script
        except Exception as e:
            metrics["swlib_errors"] += 1
            log_event(
                run_log,
                {
                    "ts": utcnow_iso(),
                    "level": "warning",
                    "event": "swlib_script_fetch_failed",
                    "local_run_id": local_run_id,
                    "correlation_id": local_run_id,
                    "item_id": item_id,
                    "kind": kind,
                    "expected_sha256": expected_sha256,
                    "error": str(e),
                },
            )
        return None

    def _fetch_script_library(
        item_id: str, expected_sha256: str | None
    ) -> tuple[str | None, str | None, str | None]:
        nonlocal scriptlib_cache_changed
        key = item_id
        cached = scriptlib_cache.get(key)
        if cached and expected_sha256:
            cached_sha = str(cached.get("sha256") or "").strip()
            if not cached_sha or cached_sha != expected_sha256:
                scriptlib_cache.pop(key, None)
                scriptlib_cache_changed = True
                cached = None

        extra_headers: dict[str, str] | None = None
        if cached and cached.get("etag"):
            extra_headers = {"If-None-Match": cached["etag"]}

        try:
            scriptlib_metrics["scriptlib_requests"] += 1
            resp = client.request_json(
                "GET",
                f"/api/v1/device/script-library/{item_id}/body",
                retries=1,
                expected_statuses={200, 304},
                extra_headers=extra_headers,
                log_fn=http_log_fn,
                correlation_id=local_run_id,
            )

            if resp.status_code == 304:
                if cached and cached.get("body"):
                    scriptlib_metrics["scriptlib_cache_hit_304"] += 1
                    return cached["body"], cached.get("sha256"), None
                scriptlib_metrics["scriptlib_cache_miss_304"] += 1
                return None, None, "script cache miss after 304"

            data = resp.data
            if isinstance(data, dict) and isinstance(data.get("body"), str):
                body = str(data["body"])
                sha_from_server = str(data.get("sha256") or "").strip()
                sha_actual = hashlib.sha256(body.encode("utf-8")).hexdigest()

                if sha_from_server and sha_from_server != sha_actual:
                    raise RuntimeError("script library body sha256 mismatch (server vs content)")
                if expected_sha256 and expected_sha256 != sha_actual:
                    raise RuntimeError("script library body sha256 mismatch (policy vs content)")

                etag = _normalize_etag(
                    resp.headers.get("etag") or resp.headers.get("ETag") or resp.headers.get("Etag")
                ) or _strong_etag_from_sha256(sha_actual)
                scriptlib_cache[key] = {
                    "body": body,
                    "sha256": sha_actual,
                    "etag": etag,
                    "updated_at": utcnow_iso(),
                }
                scriptlib_cache_changed = True
                scriptlib_metrics["scriptlib_fetched_200"] += 1
                _prune_scriptlib_cache()
                return body, sha_actual, None
        except Exception as e:
            scriptlib_metrics["scriptlib_errors"] += 1
            log_event(
                run_log,
                {
                    "ts": utcnow_iso(),
                    "level": "warning",
                    "event": "script_library_fetch_failed",
                    "local_run_id": local_run_id,
                    "correlation_id": local_run_id,
                    "item_id": item_id,
                    "expected_sha256": expected_sha256,
                    "error": str(e),
                },
            )
            return None, None, str(e)

        return None, None, "script library fetch returned unexpected payload"

    for res in resources or []:
        if not isinstance(res, dict):
            continue

        rtype = (res.get("type") or "").strip()
        if rtype == "script.powershell":
            detect_ref = res.get("detect_ref")
            remediate_ref = res.get("remediate_ref")

            # Resolve detect script if not provided inline or as a path.
            if isinstance(detect_ref, dict) and not (
                _has_any_nonempty_str(res, "detect", "script", "check", "test")
                or _has_any_nonempty_str(res, "detect_path", "detectPath", "path")
            ):
                item_id = str(detect_ref.get("id") or "").strip()
                kind = str(detect_ref.get("kind") or "detect").strip().lower() or "detect"
                expected_sha256 = str(detect_ref.get("sha256") or "").strip() or None
                if item_id:
                    script = _fetch(item_id, kind, expected_sha256)
                    if isinstance(script, str) and script.strip():
                        res["detect"] = script
                        res.pop("detect_ref", None)

            # Resolve remediation script if not provided inline or as a path.
            if isinstance(remediate_ref, dict) and not (
                _has_any_nonempty_str(res, "remediate", "remediation", "fix", "remediate_script")
                or _has_any_nonempty_str(
                    res,
                    "remediate_path",
                    "remediatePath",
                    "remediation_path",
                    "remediationPath",
                    "fix_path",
                    "fixPath",
                )
            ):
                item_id = str(remediate_ref.get("id") or "").strip()
                kind = str(remediate_ref.get("kind") or "install").strip().lower() or "install"
                # Historical UI bug: kind was sometimes sent as "remediate"; treat as "install".
                if kind in {"remediate", "remediation", "fix"}:
                    kind = "install"
                expected_sha256 = str(remediate_ref.get("sha256") or "").strip() or None
                if item_id:
                    script = _fetch(item_id, kind, expected_sha256)
                    if isinstance(script, str) and script.strip():
                        res["remediate"] = script
                        res.pop("remediate_ref", None)

        elif rtype == "winget.package":

            def _apply_script_ref(
                ref_key: str,
                script_key: str,
                expected_kind: str,
                error_key: str,
                sha_key: str,
            ) -> None:
                ref = res.get(ref_key)
                if not isinstance(ref, dict):
                    return
                if ref.get("kind") and str(ref.get("kind")).strip().lower() != expected_kind:
                    res[error_key] = f"{ref_key} kind mismatch"
                    return
                camel_script_key = "".join(
                    [script_key.split("_")[0]]
                    + [part.title() for part in script_key.split("_")[1:]]
                )
                if _has_any_nonempty_str(res, script_key, camel_script_key):
                    return
                item_id = str(ref.get("id") or "").strip()
                expected_sha = str(ref.get("sha256") or "").strip() or None
                if not item_id:
                    res[error_key] = f"{ref_key} missing id"
                    return
                body, actual_sha, err = _fetch_script_library(item_id, expected_sha)
                if body:
                    res[script_key] = body
                    res[sha_key] = expected_sha or actual_sha
                    res.pop(ref_key, None)
                elif err:
                    res[error_key] = err or "script fetch failed"

            _apply_script_ref(
                "pre_install_ref",
                "pre_install_script",
                "pre_install",
                "pre_install_ref_error",
                "pre_install_expected_sha256",
            )
            _apply_script_ref(
                "post_install_ref",
                "post_install_script",
                "post_install",
                "post_install_ref_error",
                "post_install_expected_sha256",
            )

    _prune_cache()
    if cache_changed:
        try:
            _write_swlib_script_cache(state_dir, server, {"entries": cache})
        except Exception:
            pass

    metrics["swlib_cache_entries"] = len(cache)
    metrics["swlib_cache_changed"] = bool(cache_changed)
    if metrics["swlib_requests"] > 0:
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "swlib_cache_summary",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                **metrics,
            },
        )

    _prune_scriptlib_cache()
    if scriptlib_cache_changed:
        try:
            _write_scriptlib_cache(state_dir, server, {"entries": scriptlib_cache})
        except Exception:
            pass

    scriptlib_metrics["scriptlib_cache_entries"] = len(scriptlib_cache)
    scriptlib_metrics["scriptlib_cache_changed"] = bool(scriptlib_cache_changed)
    if scriptlib_metrics["scriptlib_requests"] > 0:
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "scriptlib_cache_summary",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                **scriptlib_metrics,
            },
        )

    return resources


def enroll_device(
    server: str,
    enroll_token: str,
    device_key: str,
    tags: dict[str, Any],
    state_dir: str,
    tenant_id: str | None = None,
) -> None:
    state = AgentState.load(state_dir)
    enroll_correlation_id = f"enroll-{uuid.uuid4()}"
    client = ApiClient(server, correlation_id=enroll_correlation_id)

    headers: dict[str, str] | None = None
    if tenant_id:
        headers = {"X-Tenant-ID": str(tenant_id)}

    payload = {
        "enroll_token": enroll_token,
        "device_key": device_key,
        **_device_facts(),
        "agent_version": state.agent_version,
        "tags": tags or {},
    }

    resp = client.post_json(
        "/api/v1/enroll",
        payload,
        correlation_id=enroll_correlation_id,
        extra_headers=headers,
    )
    data = resp.data
    state.device_id = data.get("device_id")
    state.device_key = device_key

    device_token = data.get("device_token")
    if not device_token:
        raise RuntimeError("Enroll succeeded but device_token missing in response")

    state.save_device_token(state_dir, device_token)
    state.save(state_dir)
    print(f"[OK] Enrolled device_id={state.device_id} device_key={state.device_key}")

    # Emit EventLog for successful enrollment
    try:
        from . import windows_eventlog

        windows_eventlog.emit_info(
            1100,
            "Device enrolled successfully",
            {"device_id": state.device_id, "device_key": state.device_key},
        )
    except Exception:
        pass


def run_once(
    server: str,
    state_dir: str,
    force: bool = False,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> None:
    prune_run_logs(state_dir)

    state = AgentState.load(state_dir)
    state.last_server_url = server

    local_run_id = str(uuid.uuid4())
    try:
        token = state.load_device_token(state_dir)
    except Exception:
        token = None
    client = ApiClient(server, device_token=token, correlation_id=local_run_id)
    tracked_http_requests = 0
    policy_refetched_after_304 = False
    policy_http_status_initial: int | None = None
    policy_http_status_final: int | None = None
    used_skip_fast_path = False
    policy_used_local_cache = False
    started = utcnow_iso()
    run_started_dt = datetime.fromisoformat(started)
    run_log = new_run_log_path(state_dir, started, local_run_id)
    http_log = _http_log_fn(run_log, local_run_id)

    log_event(
        run_log,
        {
            "ts": started,
            "level": "info",
            "event": "run_start",
            "local_run_id": local_run_id,
            "correlation_id": local_run_id,
            "server": server,
            "device_id": state.device_id,
            "device_key": state.device_key,
            "agent_version": state.agent_version,
            "force": bool(force),
        },
    )

    # Best-effort flush; if server is down, don't crash the run
    try:
        _flush_queue(
            client,
            state,
            state_dir,
            run_log=run_log,
            local_run_id=local_run_id,
            http_log_fn=http_log,
        )
        _clear_subsystem_error(state, "queue_flush")
    except Exception as e:
        _record_subsystem_error(state, "queue_flush", e)
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "warning",
                "event": "queue_flush_failed",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "error": str(e),
            },
        )

    _emit_queue_slo_signals(state_dir=state_dir, run_log=run_log, local_run_id=local_run_id)

    policy_request_id = None
    policy_not_modified = False
    policy_etag: str | None = None
    policy_hash: str | None = None
    quick_run_reasons: list[str] = []
    cached_policy_settings = (
        dict(state.policy_agent_settings) if isinstance(state.policy_agent_settings, dict) else {}
    )
    # Fetch effective policy (MUST NOT hard-crash the whole run)
    try:
        extra = {}
        if state.last_polled_policy_etag:
            extra["If-None-Match"] = state.last_polled_policy_etag

        pol_resp = client.request_json(
            "GET",
            "/api/v1/device/policy",
            expected_statuses={200, 304},
            correlation_id=local_run_id,
            extra_headers=extra or None,
            log_fn=http_log,
        )
        tracked_http_requests += 1
        policy_http_status_initial = pol_resp.status_code
        policy_request_id = pol_resp.request_id
        policy_etag = _normalize_etag(pol_resp.headers.get("etag"))

        if pol_resp.status_code == 304:
            policy_not_modified = True
            policy_http_status_final = pol_resp.status_code
            pol = None
            policy_hash = state.last_polled_policy_hash
            # Persist any ETag the server echoed back.
            if policy_etag:
                state.last_polled_policy_etag = policy_etag
        else:
            pol = pol_resp.data
            policy_http_status_final = pol_resp.status_code

        if pol_resp.status_code != 304 and isinstance(pol, dict):
            try:
                _write_policy_cache(state_dir, server, pol)
            except Exception:
                pass

        if isinstance(pol, dict):
            policy_hash = _extract_effective_policy_hash(pol)

        # Update local cache markers (even when policy is unchanged)
        state.last_policy_poll_at = utcnow_iso()
        if policy_hash:
            state.last_polled_policy_hash = str(policy_hash)
            if not policy_etag:
                policy_etag = f'"{policy_hash}"'
        if policy_etag:
            state.last_polled_policy_etag = policy_etag
        _clear_subsystem_error(state, "policy_fetch")
    except Exception as e:
        run_ended_dt = datetime.now(timezone.utc)
        ended = run_ended_dt.isoformat()
        err = str(e)

        log_event(
            run_log,
            {
                "ts": ended,
                "level": "error",
                "event": "policy_fetch_failed",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "error": err,
            },
        )

        # Update local state + health even though we're offline
        state.last_run_at = ended
        state.last_run_status = "failed"
        state.last_run_exit = 1
        state.last_failed_at = ended
        state.consecutive_failures = int(state.consecutive_failures or 0) + 1
        _record_subsystem_error(state, "policy_fetch", err)
        state.save(state_dir)

        _write_health_safely(
            state_dir,
            state=state,
            subsystem="health_write",
            run_log=run_log,
            local_run_id=local_run_id,
        )

        # Queue a minimal offline report so backlog/flush can be tested
        try:
            mf, mb = queue_limits()
            prune_queue(state_dir, max_files=mf, max_bytes=mb)
            path = queue_report(
                state_dir, _offline_report(state=state, started=started, ended=ended, error=err)
            )
            log_event(
                run_log,
                {
                    "ts": utcnow_iso(),
                    "level": "warning",
                    "event": "offline_report_queued",
                    "local_run_id": local_run_id,
                    "correlation_id": local_run_id,
                    "queued_path": str(path),
                },
            )
        except Exception as qe:
            log_event(
                run_log,
                {
                    "ts": utcnow_iso(),
                    "level": "warning",
                    "event": "offline_report_queue_failed",
                    "local_run_id": local_run_id,
                    "correlation_id": local_run_id,
                    "error": str(qe),
                },
            )

        _emit_queue_slo_signals(state_dir=state_dir, run_log=run_log, local_run_id=local_run_id)
        print(f"[ERROR] {err}")
        return

    quick_run_allowed = False
    drift_sweep_interval_seconds = _resolve_drift_sweep_interval_seconds(cached_policy_settings)
    if policy_not_modified:
        quick_run_allowed, quick_run_reasons, drift_sweep_interval_seconds = _quick_run_decision(
            state=state,
            policy_hash=policy_hash,
            force=force,
            policy_settings=cached_policy_settings,
            now=run_started_dt,
        )

    if policy_not_modified and not quick_run_allowed:
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "policy_not_modified_full_sweep_required",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "effective_policy_hash": policy_hash,
                "quick_run_reasons": quick_run_reasons,
                "drift_sweep_interval_seconds": drift_sweep_interval_seconds,
                "force_full_sweep_pending": bool(state.force_full_sweep_pending),
                "drift_suspected": bool(state.drift_suspected),
            },
        )

    # Fast-path: if the server says the policy is Not Modified and we recently
    # completed a trusted full sweep, skip the heavy run entirely.
    if policy_not_modified and quick_run_allowed:
        used_skip_fast_path = True
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "policy_not_modified_quick_run",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "effective_policy_hash": policy_hash,
                "etag": policy_etag,
                "request_id": policy_request_id,
                "policy_http_status_initial": policy_http_status_initial,
                "policy_http_status_final": policy_http_status_final,
                "policy_not_modified": policy_not_modified,
                "policy_refetched_after_304": policy_refetched_after_304,
                "policy_hash_present": bool(policy_hash),
                "used_skip_fast_path": used_skip_fast_path,
                "policy_used_local_cache": policy_used_local_cache,
                "tracked_http_requests": tracked_http_requests,
                "validation_mode": "quick",
                "last_full_sweep_at": state.last_full_sweep_at,
                "last_observed_state_hash": state.last_observed_state_hash,
                "drift_sweep_interval_seconds": drift_sweep_interval_seconds,
            },
        )

        ended = utcnow_iso()
        fast_path_report: dict[str, Any] = {
            "correlation_id": local_run_id,
            "started_at": started,
            "ended_at": ended,
            "status": "succeeded",
            "run_kind": "heartbeat",
            "agent_version": state.agent_version,
            "supported_resource_types": _supported_resource_types(),
            "effective_policy_hash": policy_hash,
            "policy_snapshot": {
                "effective_policy_hash": policy_hash,
            },
            "summary": {
                "run_kind": "heartbeat",
                "reason": "policy_not_modified_quick",
                "policy_fresh": True,
                "validation_mode": "quick",
                "policy_etag": policy_etag,
                "items_total": 0,
                "items_failed": 0,
                "items_changed": 0,
                "drift_suspected": bool(state.drift_suspected),
                "drift_reasons": list(state.drift_reasons or []),
                "last_full_sweep_at": state.last_full_sweep_at,
                "last_observed_state_hash": state.last_observed_state_hash,
                "drift_sweep_interval_seconds": drift_sweep_interval_seconds,
            },
            "items": [],
            "logs": [
                {
                    "ts": ended,
                    "level": "info",
                    "message": "Policy unchanged; skipped full sweep",
                    "data": {"policy_etag": policy_etag, "effective_policy_hash": policy_hash},
                }
            ],
        }

        # Still report liveness to the server so UI can show the device is active.
        try:
            client.post_json(
                "/api/v1/device/reports",
                fast_path_report,
                log_fn=http_log,
                correlation_id=local_run_id,
            )
            tracked_http_requests += 1
            state.last_http_ok_at = ended
            state.last_reported_policy_hash = policy_hash
            _clear_subsystem_error(state, "report_post")
        except Exception as e:
            _record_subsystem_error(state, "report_post", e)
            log_event(
                run_log,
                {
                    "ts": utcnow_iso(),
                    "level": "warning",
                    "event": "policy_not_modified_report_failed",
                    "local_run_id": local_run_id,
                    "correlation_id": local_run_id,
                    "error": str(e),
                },
            )
            try:
                mf, mb = queue_limits()
                prune_queue(state_dir, max_files=mf, max_bytes=mb)
                path = queue_report(state_dir, fast_path_report)
                log_event(
                    run_log,
                    {
                        "ts": utcnow_iso(),
                        "level": "warning",
                        "event": "offline_report_queued",
                        "local_run_id": local_run_id,
                        "correlation_id": local_run_id,
                        "queued_path": str(path),
                    },
                )
            except Exception as qe:
                log_event(
                    run_log,
                    {
                        "ts": utcnow_iso(),
                        "level": "warning",
                        "event": "offline_report_queue_failed",
                        "local_run_id": local_run_id,
                        "correlation_id": local_run_id,
                        "error": str(qe),
                    },
                )

        state.last_run_at = ended
        state.last_success_at = ended
        state.last_quick_run_at = ended
        state.last_run_status = "succeeded"
        state.last_run_exit = 0
        state.consecutive_failures = 0
        state.save(state_dir)
        try:
            write_health(state_dir, state=state)
        except Exception:
            pass
        _emit_queue_slo_signals(state_dir=state_dir, run_log=run_log, local_run_id=local_run_id)
        return

    # A 304 means "snapshot unchanged", but if we haven't applied the current
    # snapshot yet (or this is a forced run) we still need the full document to
    # execute the run.
    if policy_not_modified and pol is None:
        should_refetch_after_304 = bool(
            force or state.force_full_sweep_pending or getattr(state, "drift_suspected", False)
        )
        cached_pol = None if should_refetch_after_304 else _load_policy_cache(state_dir, server)
        if cached_pol is not None:
            cached_hash: str | None = None
            if isinstance(cached_pol, dict):
                cached_hash = _extract_effective_policy_hash(cached_pol)
                if not cached_hash:
                    cached_hash = _canonical_policy_hash(cached_pol)

            # Defensive: if server says "not modified" for hash H but local cache is
            # hash K (K != H), local cache is stale/corrupt. Refetch full policy.
            if policy_hash and cached_hash and cached_hash != policy_hash:
                cached_pol = None

        if cached_pol is not None:
            pol = cached_pol
            policy_used_local_cache = True
            if isinstance(pol, dict):
                new_hash = _extract_effective_policy_hash(pol)
                if new_hash:
                    policy_hash = new_hash
        else:
            pol_resp2 = client.request_json(
                "GET",
                "/api/v1/device/policy",
                expected_statuses={200},
                correlation_id=local_run_id,
                log_fn=http_log,
            )
            tracked_http_requests += 1
            policy_http_status_final = pol_resp2.status_code
            policy_request_id = pol_resp2.request_id
            policy_etag = _normalize_etag(pol_resp2.headers.get("etag")) or policy_etag
            pol = pol_resp2.data
            policy_refetched_after_304 = True
            if isinstance(pol, dict):
                new_hash = _extract_effective_policy_hash(pol)
                if new_hash:
                    policy_hash = new_hash
                try:
                    _write_policy_cache(state_dir, server, pol)
                except Exception:
                    pass
            policy_not_modified = False
    pol_data: dict[str, Any] = pol if isinstance(pol, dict) else {}

    server_hash = _extract_effective_policy_hash(pol_data)
    effective_hash = server_hash or (_canonical_policy_hash(pol_data) if pol_data else None)

    mode = pol_data.get("mode", "enforce") or "enforce"
    doc: dict[str, Any] = pol_data.get("document") or {}
    if not isinstance(doc, dict):
        doc = {}
    resources = doc.get("resources") or []
    policy_agent_settings = _as_dict(pol_data.get("agent_settings"))
    state.policy_agent_settings = dict(policy_agent_settings)
    drift_sweep_interval_seconds = _resolve_drift_sweep_interval_seconds(policy_agent_settings)

    if (
        effective_hash
        and state.last_full_sweep_policy_hash
        and effective_hash != state.last_full_sweep_policy_hash
    ):
        state.mark_drift("policy_changed")
    elif effective_hash and not state.last_full_sweep_policy_hash:
        state.mark_drift("full_sweep_missing")

    # Resolve PowerShell script references (software library) into inline scripts.
    if isinstance(resources, list) and resources:
        resources = _hydrate_powershell_script_refs(
            resources,
            state_dir=state_dir,
            server=server,
            client=client,
            run_log=run_log,
            local_run_id=local_run_id,
            http_log_fn=http_log,
        )

    no_policy_assigned = (
        len(resources) == 0
        and not pol_data.get("policy_name")
        and not pol_data.get("policy_id")
        and not (pol_data.get("sources") or [])
    )

    log_event(
        run_log,
        {
            "ts": utcnow_iso(),
            "level": "info",
            "event": "policy_fetched",
            "local_run_id": local_run_id,
            "correlation_id": local_run_id,
            "mode": mode,
            "effective_policy_hash": effective_hash,
            "run_kind": "apply",
            "resources_count": len(resources),
            "agent_settings_count": len(policy_agent_settings),
            "no_policy_assigned": bool(no_policy_assigned),
            "policy_id": pol_data.get("policy_id"),
            "policy_name": pol_data.get("policy_name"),
            "request_id": policy_request_id,
            "policy_http_status_initial": policy_http_status_initial,
            "policy_http_status_final": policy_http_status_final,
            "policy_not_modified": policy_not_modified,
            "policy_refetched_after_304": policy_refetched_after_304,
            "policy_hash_present": bool(policy_hash),
            "used_skip_fast_path": used_skip_fast_path,
            "policy_used_local_cache": policy_used_local_cache,
            "tracked_http_requests": tracked_http_requests,
            "validation_mode": "full",
            "drift_suspected": bool(state.drift_suspected),
            "drift_reasons": list(state.drift_reasons or []),
            "drift_sweep_interval_seconds": drift_sweep_interval_seconds,
        },
    )

    logs: list[dict[str, Any]] = [
        {
            "ts": started,
            "level": "info",
            "message": "Run started",
            "data": {
                "correlation_id": local_run_id,
                "mode": mode,
                "resources": len(resources),
                "no_policy_assigned": bool(no_policy_assigned),
            },
        }
    ]

    if no_policy_assigned:
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "no_policy_assigned",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
            },
        )

    def _progress(event: dict[str, Any]) -> None:
        try:
            payload = {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "run_progress",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
            }
            payload.update(event or {})
            log_event(run_log, payload)
        except Exception:
            pass
        if on_progress is not None:
            try:
                on_progress(event)
            except Exception:
                pass

    # Execute resources via engine/handlers
    engine = PolicyEngine(default_handlers(progress_cb=_progress))
    eng = engine.run(resources, mode=mode, on_progress=_progress)

    items: list[dict[str, Any]] = eng.items
    logs.extend(eng.logs)
    ok = eng.ok
    failed = eng.failed

    transition_counts = _apply_resource_transitions(state=state, items=items, logs=logs)

    items_changed = sum(1 for it in items if bool(it.get("changed")))
    items_failed = int(failed)
    items_total = len(items)

    for ir in eng.results:
        item = ir.item
        success = ir.success
        ordinal = int(item.get("ordinal") or 0)

        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info" if success else "error",
                "event": "run_item_result",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "ordinal": ordinal,
                "resource_type": item.get("resource_type"),
                "resource_id": item.get("resource_id"),
                "status_detect": item.get("status_detect"),
                "status_remediate": item.get("status_remediate"),
                "status_validate": item.get("status_validate"),
                "changed": bool(item.get("changed")),
                "compliant_before": item.get("compliant_before"),
                "compliant_after": item.get("compliant_after"),
            },
        )

    run_ended_dt = datetime.now(timezone.utc)
    ended = run_ended_dt.isoformat()
    status = "succeeded" if items_failed == 0 else "failed"

    logs.append(
        {
            "ts": utcnow_iso(),
            "level": "info",
            "message": "Run finished",
            "data": {
                "correlation_id": local_run_id,
                "ok": ok,
                "failed": items_failed,
                "status": status,
            },
        }
    )

    observed_state_hash = _compute_observed_state_hash(items)

    duration_ms: int | None = None
    try:
        duration_ms = int((run_ended_dt - run_started_dt).total_seconds() * 1000)
    except Exception:
        duration_ms = None

    # Use snake_case for server + ui; keep a couple legacy keys too.
    summary: dict[str, Any] = {
        "items_total": items_total,
        "duration_ms": duration_ms,
        "run_kind": "apply",
        "validation_mode": "full",
        "items_failed": items_failed,
        "items_changed": items_changed,
        "ok": ok,
        "failed": items_failed,  # legacy
        "itemsTotal": items_total,  # legacy
        "observed_state_hash": observed_state_hash,
        "transition_counts": transition_counts,
        "last_full_sweep_at": state.last_full_sweep_at,
        "last_observed_state_hash": observed_state_hash,
        "drift_sweep_interval_seconds": drift_sweep_interval_seconds,
    }
    if no_policy_assigned:
        summary.setdefault("reason", "no_policy_assigned")
    unsupported_resource_types = sorted(
        {
            str((item.get("resource_type") or "")).strip()
            for item in items
            if isinstance(item.get("error"), dict)
            and str(item["error"].get("type") or "").strip().lower() == "unsupported_resource"
            and str((item.get("resource_type") or "")).strip()
        }
    )
    if unsupported_resource_types:
        summary["reason"] = "unsupported_resource_types"
        summary["unsupported_resource_types"] = unsupported_resource_types

    if status == "succeeded":
        state.clear_drift()
        state.force_full_sweep_pending = False
        state.last_full_sweep_at = ended
        state.last_full_sweep_policy_hash = effective_hash
    else:
        state.mark_drift("last_full_sweep_failed")

    summary["drift_suspected"] = bool(state.drift_suspected)
    summary["drift_reasons"] = list(state.drift_reasons or [])
    summary["last_full_sweep_at"] = state.last_full_sweep_at

    log_event(
        run_log,
        {
            "ts": utcnow_iso(),
            "level": "info",
            "event": "run_summary",
            "local_run_id": local_run_id,
            "correlation_id": local_run_id,
            "status": status,
            "ok": ok,
            "items_total": items_total,
            "duration_ms": duration_ms,
            "run_kind": "apply",
            "validation_mode": "full",
            "items_failed": items_failed,
            "items_changed": items_changed,
            "observed_state_hash": observed_state_hash,
            "transition_counts": transition_counts,
            "reason": summary.get("reason"),
            "drift_suspected": summary.get("drift_suspected"),
            "drift_reasons": summary.get("drift_reasons"),
        },
    )

    report: dict[str, Any] = {
        "correlation_id": local_run_id,
        "started_at": started,
        "ended_at": ended,
        "status": status,
        "agent_version": state.agent_version,
        "supported_resource_types": _supported_resource_types(),
        "effective_policy_hash": effective_hash,
        "run_kind": "apply",
        "policy_snapshot": {
            "policy_id": pol_data.get("policy_id"),
            "policy_name": pol_data.get("policy_name"),
            "effective_policy_hash": effective_hash,
            "run_kind": "apply",
        },
        "summary": summary,
        "items": items,
        "logs": logs,
    }

    # Update local state regardless of report POST success
    state.last_run_at = ended
    if status == "succeeded" and effective_hash:
        state.last_applied_policy_hash = effective_hash
    state.last_observed_state_hash = observed_state_hash
    state.last_run_status = status
    state.last_run_exit = 0 if status == "succeeded" else 1

    if status == "succeeded":
        state.last_success_at = ended
        state.consecutive_failures = 0
    else:
        state.last_failed_at = ended
        state.consecutive_failures = int(state.consecutive_failures or 0) + 1

    state.save(state_dir)

    # Emit EventLog for run summary (success or failure)
    try:
        from pathlib import Path

        from . import windows_eventlog

        queue_depth = 0
        try:
            queue_dir = Path(state_dir) / "queue"
            if queue_dir.exists():
                queue_depth = len([p for p in queue_dir.glob("*.json") if p.is_file()])
        except Exception:
            pass

        if status == "succeeded":
            windows_eventlog.emit_info(
                1300,
                "Policy run succeeded",
                {
                    "policy_hash": effective_hash,
                    "duration_ms": duration_ms,
                    "items_total": items_total,
                    "items_changed": items_changed,
                    "items_failed": items_failed,
                    "queue_depth": queue_depth,
                },
            )
        else:
            windows_eventlog.emit_error(
                1301,
                "Policy run failed",
                {
                    "policy_hash": effective_hash,
                    "duration_ms": duration_ms,
                    "items_failed": items_failed,
                    "reason": summary.get("reason"),
                    "queue_depth": queue_depth,
                },
            )
    except Exception:
        pass

    # Always write health.json
    try:
        hp = write_health(state_dir, state=state)
        _clear_subsystem_error(state, "health_write")
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "health_written",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "path": str(hp),
            },
        )
    except Exception as e:
        _record_subsystem_error(state, "health_write", e)
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "warning",
                "event": "health_write_failed",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "error": str(e),
            },
        )

    # Post report (fallback to queue)
    try:
        resp = client.post_json(
            "/api/v1/device/reports",
            report,
            retries=1,
            log_fn=http_log,
            correlation_id=local_run_id,
        )
        tracked_http_requests += 1
        run_id = resp.data.get("run_id")
        report_request_id = resp.request_id
        print(f"[OK] Posted report run_id={run_id}")

        state.last_reported_policy_hash = effective_hash
        state.last_http_ok_at = utcnow_iso()
        _clear_subsystem_error(state, "report_post")
        state.save(state_dir)

        try:
            write_health(state_dir, state=state)
        except Exception:
            pass

        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "report_posted",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "server_run_id": run_id,
                "effective_policy_hash": effective_hash,
                "run_kind": "apply",
                "request_id": report_request_id,
            },
        )

        # Emit EventLog for successful report submission
        try:
            from . import windows_eventlog

            duration_s = (datetime.fromisoformat(ended) - run_started_dt).total_seconds()
            windows_eventlog.emit_info(
                1400,
                "Report submitted successfully",
                {
                    "run_id": run_id,
                    "policy_hash": effective_hash,
                    "duration_s": round(duration_s, 1),
                },
            )
        except Exception:
            pass
    except Exception as e:
        _record_subsystem_error(state, "report_post", e)
        mf, mb = queue_limits()
        stats1 = prune_queue(state_dir, max_files=mf, max_bytes=mb)
        if stats1.get("removed_files", 0) > 0:
            print(
                f"[WARN] Pruned queued reports before enqueue: removed_files={stats1['removed_files']} removed_bytes={stats1['removed_bytes']}"
            )

        path = queue_report(state_dir, report)
        print(f"[WARN] Failed to post report ({e}); queued at {path}")

        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "warning",
                "event": "report_queued",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "error": str(e),
                "queued_path": str(path),
                "effective_policy_hash": effective_hash,
                "run_kind": "apply",
            },
        )

        # Emit EventLog for queued report
        try:
            from . import windows_eventlog

            windows_eventlog.emit_warning(
                1401,
                "Report submit failed; queued locally",
                {"error": str(e), "queued_path": str(path)},
            )
        except Exception:
            pass

        stats2 = prune_queue(state_dir, max_files=mf, max_bytes=mb)
        if stats2.get("removed_files", 0) > 0:
            print(
                f"[WARN] Pruned queued reports after enqueue: removed_files={stats2['removed_files']} removed_bytes={stats2['removed_bytes']}"
            )

        _write_health_safely(
            state_dir,
            state=state,
            subsystem="health_write",
            run_log=run_log,
            local_run_id=local_run_id,
        )

    _emit_queue_slo_signals(state_dir=state_dir, run_log=run_log, local_run_id=local_run_id)


def _flush_queue(
    client: ApiClient,
    state: AgentState,
    state_dir: str,
    *,
    run_log=None,
    local_run_id: str | None = None,
    http_log_fn: LogFn | None = None,
) -> None:
    http_log = http_log_fn or _http_log_fn(run_log, local_run_id)

    mf, mb = queue_limits()
    stats = prune_queue(state_dir, max_files=mf, max_bytes=mb)
    if stats.get("removed_files", 0) > 0:
        print(
            f"[WARN] Pruned queued reports: removed_files={stats['removed_files']} removed_bytes={stats['removed_bytes']}"
        )
        if run_log is not None:
            log_event(
                run_log,
                {
                    "ts": utcnow_iso(),
                    "level": "warning",
                    "event": "queue_pruned",
                    "local_run_id": local_run_id,
                    "correlation_id": local_run_id,
                    "removed_files": stats.get("removed_files"),
                    "removed_bytes": stats.get("removed_bytes"),
                },
            )

    queued = iter_queued_reports(state_dir)
    if not queued:
        return

    if run_log is not None:
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "queue_flush_start",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "queued_count": len(queued),
            },
        )

    changed = False
    flushed = 0

    for path in queued[:20]:
        try:
            report = json.loads(path.read_text(encoding="utf-8-sig"))
            client.post_json(
                "/api/v1/device/reports",
                report,
                retries=1,
                log_fn=http_log,
                correlation_id=local_run_id,
            )
            delete_queued(path)
            flushed += 1
            print(f"[OK] Flushed queued report: {path.name}")

            effective_hash = report.get("effective_policy_hash")
            if effective_hash:
                state.last_reported_policy_hash = str(effective_hash)
                state.last_http_ok_at = utcnow_iso()
                changed = True
        except Exception as e:
            if run_log is not None:
                log_event(
                    run_log,
                    {
                        "ts": utcnow_iso(),
                        "level": "warning",
                        "event": "queue_flush_error",
                        "local_run_id": local_run_id,
                        "correlation_id": local_run_id,
                        "error": str(e),
                        "stopped_after_flushed": flushed,
                    },
                )
            break

    if run_log is not None:
        log_event(
            run_log,
            {
                "ts": utcnow_iso(),
                "level": "info",
                "event": "queue_flush_end",
                "local_run_id": local_run_id,
                "correlation_id": local_run_id,
                "flushed": flushed,
            },
        )

    if changed:
        state.save(state_dir)
        _write_health_safely(
            state_dir,
            state=state,
            subsystem="health_write",
            run_log=run_log,
            local_run_id=local_run_id,
        )


def heartbeat_once(*, server: str, state_dir: str, log_console: bool = False) -> dict[str, Any]:
    """Lightweight 'I'm alive' run.

    Behavior:
      - Fetch /api/v1/device/policy (auth check + policy hash, updates last_seen_at server-side)
      - POST /api/v1/device/reports with run_kind="heartbeat" (best-effort)
      - Update local state + health.json

    Returns a small dict:
      {"ok": bool, "post_ok": bool, "policy_changed": bool, "effective_policy_hash": str|None}
    """

    state = AgentState.load(state_dir)
    state.last_server_url = server

    local_run_id = str(uuid.uuid4())
    started_dt = datetime.now(timezone.utc)
    started = started_dt.isoformat()

    # Heartbeats should be quick and never hang the agent.
    timeout_s = 15

    try:
        device_token = state.load_device_token(state_dir)
    except Exception as e:
        # Not enrolled yet.
        enroll_err = str(e)
        state.last_heartbeat_at = utcnow_iso()
        state.last_heartbeat_status = "failed"
        _record_subsystem_error(state, "heartbeat_token", enroll_err)
        state.save(state_dir)
        _write_health_safely(state_dir, state=state, subsystem="health_write")
        if log_console:
            print(f"[heartbeat] not enrolled: {enroll_err}")
        return {
            "ok": False,
            "post_ok": False,
            "policy_changed": False,
            "effective_policy_hash": None,
            "error": enroll_err,
        }

    client = ApiClient(
        server, device_token=device_token, correlation_id=local_run_id, timeout_s=timeout_s
    )

    effective_hash: str | None = None
    mode: str | None = None
    policy_doc: dict[str, Any] = {}
    policy_changed = False
    ok = False
    post_ok = False
    err: str | None = None

    # Policy fetch metadata (used for tracing / health output)
    policy_not_modified = False
    policy_etag: str | None = None

    # Fetch policy (this updates last_seen_at server-side).
    try:
        extra_headers: dict[str, str] | None = None
        if state.last_polled_policy_etag:
            extra_headers = {"If-None-Match": state.last_polled_policy_etag}

        pol_resp = client.request_json(
            "GET",
            "/api/v1/device/policy",
            correlation_id=local_run_id,
            expected_statuses={200, 304},
            extra_headers=extra_headers,
            retries=0,
        )

        if pol_resp.status_code == 304:
            # Not Modified: do not assume we have a policy snapshot here.
            effective_hash = state.last_polled_policy_hash
            state.last_policy_poll_at = started
            state.last_http_ok_at = started
            etag = _normalize_etag(pol_resp.headers.get("etag"))
            if etag:
                state.last_polled_policy_etag = etag
            policy_not_modified = True
            policy_etag = etag
            ok = True
            _clear_subsystem_error(state, "heartbeat_policy_fetch")
        else:
            pol = pol_resp.data or {}
            effective_hash = pol.get("effective_policy_hash") or None
            if not effective_hash:
                effective_hash = _canonical_policy_hash(pol)

            mode = (pol.get("mode") or None) if isinstance(pol, dict) else None
            policy_doc = (pol.get("document") or {}) if isinstance(pol, dict) else {}

            state.last_policy_poll_at = started
            state.last_polled_policy_hash = effective_hash
            state.last_http_ok_at = started
            etag = _normalize_etag(pol_resp.headers.get("etag"))
            if etag:
                state.last_polled_policy_etag = etag
            policy_not_modified = False
            policy_etag = etag
            ok = True
            _clear_subsystem_error(state, "heartbeat_policy_fetch")
    except Exception as e:
        err = str(e)
        ended = utcnow_iso()
        state.last_heartbeat_at = ended
        state.last_heartbeat_status = "failed"
        _record_subsystem_error(state, "heartbeat_policy_fetch", err)
        state.save(state_dir)
        _write_health_safely(state_dir, state=state, subsystem="health_write")
        if log_console:
            print(f"[heartbeat] failed to fetch policy: {err}")
        return {
            "ok": False,
            "post_ok": False,
            "policy_changed": False,
            "effective_policy_hash": None,
            "error": err,
        }

    if effective_hash and state.last_applied_policy_hash:
        policy_changed = effective_hash != state.last_applied_policy_hash

    ended_dt = datetime.now(timezone.utc)
    ended = ended_dt.isoformat()
    try:
        duration_ms = int((ended_dt - started_dt).total_seconds() * 1000)
    except Exception:
        duration_ms = None

    report = {
        "correlation_id": local_run_id,
        "started_at": started,
        "ended_at": ended,
        "status": "succeeded",
        "run_kind": "heartbeat",
        "agent_version": state.agent_version,
        "supported_resource_types": _supported_resource_types(),
        "effective_policy_hash": effective_hash,
        "policy_snapshot": {"mode": mode, "document": policy_doc},
        "summary": {
            "run_kind": "heartbeat",
            "duration_ms": duration_ms,
            "policy_changed": bool(policy_changed),
            "policy_fresh": bool(effective_hash) and not bool(policy_changed),
            "policy_cache": "not_modified" if policy_not_modified else "fetched",
            "policy_etag": policy_etag,
            "items_total": 0,
            "items_failed": 0,
            "items_changed": 0,
        },
        "items": [],
        "logs": [
            {
                "ts": started,
                "level": "info",
                "message": "Heartbeat",
                "data": {
                    "effective_policy_hash": effective_hash,
                    "policy_changed": bool(policy_changed),
                    "policy_cache": "not_modified" if policy_not_modified else "fetched",
                    "policy_etag": policy_etag,
                    "mode": mode,
                },
            }
        ],
    }

    # Best-effort: heartbeats are not queued.
    try:
        client.post_json(
            "/api/v1/device/reports",
            report,
            retries=0,
            correlation_id=local_run_id,
        )
        post_ok = True
        state.last_http_ok_at = utcnow_iso()
        _clear_subsystem_error(state, "heartbeat_report")
    except Exception as e:
        err = str(e)
        post_ok = False
        _record_subsystem_error(state, "heartbeat_report", err)

    state.last_heartbeat_at = ended
    state.last_heartbeat_status = "succeeded" if post_ok else "failed"
    state.save(state_dir)
    try:
        hp = write_health(state_dir, state=state)
        _clear_subsystem_error(state, "health_write")
        if log_console:
            print(f"[heartbeat] wrote health to {hp}")
    except Exception as e:
        _record_subsystem_error(state, "health_write", e)
        if log_console:
            print(f"[heartbeat] failed to write health: {e}")

    if log_console:
        if post_ok:
            print(
                f"[heartbeat] ok effective_policy_hash={effective_hash} policy_changed={policy_changed}"
            )
        else:
            print(f"[heartbeat] post failed: {err}")

    return {
        "ok": bool(ok),
        "post_ok": bool(post_ok),
        "policy_changed": bool(policy_changed),
        "effective_policy_hash": effective_hash,
        "error": err,
    }
