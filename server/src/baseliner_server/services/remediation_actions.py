from __future__ import annotations

import uuid
from typing import Any

from baseliner_server.db.models import RemediationPlaybook

_ACTION_GRAPH_VERSION = 1
_RESERVED_FIX_PARAM_KEYS = {"action_graph_version", "actions", "legacy_fix_params"}

ActionType = str
RemediationAction = dict[str, Any]


def _coerce_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    return {}


def _coerce_bool(value: Any, *, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _normalize_action(raw: Any, *, idx: int) -> RemediationAction:
    if not isinstance(raw, dict):
        raise ValueError(f"actions[{idx}] must be an object")

    action_type = str(raw.get("action_type") or raw.get("type") or "").strip().lower()
    if action_type not in {"script", "api", "command"}:
        raise ValueError(f"actions[{idx}].action_type must be script, api, or command")

    action_id = str(raw.get("action_id") or raw.get("id") or "").strip() or str(uuid.uuid4())
    title = str(raw.get("title") or raw.get("name") or "").strip()
    if not title:
        if action_type == "script":
            title = f"Script action {idx + 1}"
        elif action_type == "api":
            title = f"API action {idx + 1}"
        else:
            title = f"Command action {idx + 1}"

    normalized: RemediationAction = {
        "action_id": action_id,
        "action_type": action_type,
        "title": title,
        "enabled": _coerce_bool(raw.get("enabled"), default=True),
    }

    timeout_raw = raw.get("timeout_seconds")
    if timeout_raw is not None:
        try:
            timeout = int(timeout_raw)
        except Exception as exc:  # pragma: no cover - defensive
            raise ValueError(f"actions[{idx}].timeout_seconds must be an integer") from exc
        if timeout <= 0:
            raise ValueError(f"actions[{idx}].timeout_seconds must be greater than 0")
        normalized["timeout_seconds"] = timeout

    if action_type == "script":
        script_id = str(raw.get("script_id") or "").strip()
        if not script_id:
            raise ValueError(f"actions[{idx}].script_id is required for script actions")
        normalized["script_id"] = script_id
        normalized["params"] = _coerce_dict(raw.get("params"))
        return normalized

    if action_type == "api":
        api_action = str(raw.get("api_action") or raw.get("operation") or "").strip()
        if not api_action:
            raise ValueError(f"actions[{idx}].api_action is required for api actions")
        normalized["api_action"] = api_action
        normalized["api_params"] = _coerce_dict(raw.get("api_params") or raw.get("params"))
        return normalized

    normalized["command_type"] = (
        str(raw.get("command_type") or "one_off").strip().lower() or "one_off"
    )
    normalized["command_payload"] = _coerce_dict(raw.get("command_payload") or raw.get("payload"))
    return normalized


def normalize_actions(raw_actions: Any) -> list[RemediationAction]:
    if raw_actions is None:
        return []
    if not isinstance(raw_actions, list):
        raise ValueError("actions must be a list")
    return [_normalize_action(raw, idx=idx) for idx, raw in enumerate(raw_actions)]


def extract_legacy_fix_params(fix_params_json: Any) -> dict[str, Any]:
    data = _coerce_dict(fix_params_json)
    if not data:
        return {}
    nested = data.get("legacy_fix_params")
    if isinstance(nested, dict):
        return dict(nested)
    if any(key in data for key in _RESERVED_FIX_PARAM_KEYS):
        out = {
            key: value
            for key, value in data.items()
            if key not in _RESERVED_FIX_PARAM_KEYS and isinstance(key, str)
        }
        return out
    return dict(data)


def actions_for_playbook(playbook: RemediationPlaybook) -> list[RemediationAction]:
    fix_params = _coerce_dict(playbook.fix_params_json)
    try:
        parsed = normalize_actions(fix_params.get("actions"))
    except ValueError:
        parsed = []
    if parsed:
        return parsed

    if playbook.fix_script_id:
        return [
            {
                "action_id": "legacy-fix-script",
                "action_type": "script",
                "title": "Legacy fix script",
                "enabled": True,
                "script_id": str(playbook.fix_script_id),
                "params": extract_legacy_fix_params(playbook.fix_params_json),
            }
        ]
    return []


def write_actions_to_playbook(
    playbook: RemediationPlaybook,
    *,
    actions: list[RemediationAction],
    legacy_fix_params: dict[str, Any] | None = None,
) -> None:
    payload: dict[str, Any] = {
        "action_graph_version": _ACTION_GRAPH_VERSION,
        "actions": actions,
    }

    legacy_params = legacy_fix_params
    if legacy_params is None:
        legacy_params = extract_legacy_fix_params(playbook.fix_params_json)
    payload["legacy_fix_params"] = legacy_params or {}
    playbook.fix_params_json = payload

    if len(actions) == 1 and actions[0].get("action_type") == "script":
        script_id_raw = str(actions[0].get("script_id") or "").strip()
        if script_id_raw:
            try:
                playbook.fix_script_id = uuid.UUID(script_id_raw)
            except ValueError:
                playbook.fix_script_id = None
        else:
            playbook.fix_script_id = None
    elif not actions and playbook.fix_script_id is not None:
        # keep existing fix_script_id for legacy compatibility when callers clear action graph
        pass
    else:
        playbook.fix_script_id = None


def merge_legacy_payload(
    *,
    playbook: RemediationPlaybook,
    actions: list[RemediationAction] | None = None,
    fix_script_id: str | None = None,
    fix_params_json: dict[str, Any] | None = None,
) -> list[RemediationAction]:
    if actions is not None:
        normalized_actions = normalize_actions(actions)
        write_actions_to_playbook(
            playbook,
            actions=normalized_actions,
            legacy_fix_params=fix_params_json,
        )
        return normalized_actions

    script_id = str(fix_script_id or "").strip()
    legacy_params = fix_params_json or extract_legacy_fix_params(playbook.fix_params_json)

    if script_id:
        normalized_actions = normalize_actions(
            [
                {
                    "action_type": "script",
                    "title": "Script remediation",
                    "script_id": script_id,
                    "params": legacy_params,
                    "enabled": True,
                }
            ]
        )
        write_actions_to_playbook(
            playbook,
            actions=normalized_actions,
            legacy_fix_params=legacy_params,
        )
        return normalized_actions

    current_actions = actions_for_playbook(playbook)
    if (
        fix_params_json is not None
        and len(current_actions) == 1
        and current_actions[0].get("action_type") == "script"
    ):
        current_actions[0]["params"] = legacy_params
        write_actions_to_playbook(
            playbook,
            actions=current_actions,
            legacy_fix_params=legacy_params,
        )
        return current_actions

    if current_actions:
        write_actions_to_playbook(
            playbook,
            actions=current_actions,
            legacy_fix_params=legacy_params,
        )
        return current_actions

    # Persist a graph wrapper even for empty action catalogs to keep representation stable.
    write_actions_to_playbook(
        playbook,
        actions=[],
        legacy_fix_params=legacy_params,
    )
    return []


def primary_executor_type(actions: list[RemediationAction]) -> str:
    if not actions:
        return "none"
    first = str(actions[0].get("action_type") or "").strip().lower()
    if first == "script":
        return "device_script"
    if first == "api":
        return "internal_api"
    if first == "command":
        return "device_command"
    return first or "none"


def step_order_for_actions(actions: list[RemediationAction]) -> list[str]:
    if not actions:
        return [
            "retry_run",
            "run_fix_script",
            "retry_run_validate",
            "collect_diagnostics",
            "emit_webhook",
        ]
    dynamic_steps = [f"execute_action:{idx + 1}" for idx, _ in enumerate(actions)]
    return [
        "retry_run",
        *dynamic_steps,
        "retry_run_validate",
        "collect_diagnostics",
        "emit_webhook",
    ]


def step_order_for_playbook(playbook: RemediationPlaybook) -> list[str]:
    return step_order_for_actions(actions_for_playbook(playbook))
