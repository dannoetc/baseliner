from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

dpapi_stub = types.ModuleType("baseliner_agent.security.dpapi")
dpapi_stub.protect_bytes = lambda b, local_machine=None: b  # type: ignore[attr-defined]
dpapi_stub.unprotect_bytes = lambda b: b  # type: ignore[attr-defined]
sys.modules.setdefault("baseliner_agent.security.dpapi", dpapi_stub)

from baseliner_agent.agent import _apply_resource_transitions  # noqa: E402
from baseliner_agent.state import AgentState  # noqa: E402


def _winget_item(*, installed: bool, version: str, changed: bool = False) -> dict:
    return {
        "resource_type": "winget.package",
        "resource_id": "microsoft.teams",
        "ordinal": 1,
        "changed": changed,
        "evidence": {
            "detect": {
                "requested_package_id": "Microsoft.Teams",
                "installed": installed,
                "version": version,
            },
            "validate": {
                "installed": installed,
                "version": version,
                "confidence": {"level": "high", "reasons": ["winget_reports_installed"]},
            },
        },
    }


def test_resource_transition_emits_installed_and_uninstalled_events() -> None:
    state = AgentState()
    logs: list[dict] = []

    first = _winget_item(installed=False, version="")
    counts = _apply_resource_transitions(state=state, items=[first], logs=logs)
    assert counts == {}
    assert first["evidence"]["transition"]["event_type"] == "no_change"

    logs = []
    second = _winget_item(installed=True, version="1.0.0", changed=True)
    counts = _apply_resource_transitions(state=state, items=[second], logs=logs)
    assert counts["installed"] == 1
    assert second["evidence"]["transition"]["event_type"] == "installed"
    assert second["evidence"]["transition"]["changed_by_agent"] is True
    assert any(entry.get("message") == "resource state transition" for entry in logs)

    logs = []
    third = _winget_item(installed=False, version="")
    counts = _apply_resource_transitions(state=state, items=[third], logs=logs)
    assert counts["uninstalled"] == 1
    assert third["evidence"]["transition"]["event_type"] == "uninstalled"


def test_resource_transition_records_upgrade() -> None:
    state = AgentState()
    logs: list[dict] = []

    _apply_resource_transitions(
        state=state, items=[_winget_item(installed=True, version="1.0.0")], logs=logs
    )
    logs = []
    upgrade = _winget_item(installed=True, version="1.1.0")
    counts = _apply_resource_transitions(state=state, items=[upgrade], logs=logs)

    assert counts["upgraded"] == 1
    assert upgrade["evidence"]["transition"]["event_type"] == "upgraded"


# ---------------------------------------------------------------------------
# Generic (non-winget) resource transition tracking
# ---------------------------------------------------------------------------


def _generic_item(
    *,
    rtype: str,
    rid: str,
    compliant_after: bool,
    changed: bool = False,
    validate_result: dict | None = None,
) -> dict:
    evidence: dict = {}
    if validate_result is not None:
        evidence["validate"] = {"result": validate_result, "exit_code": 0 if compliant_after else 1}
    return {
        "resource_type": rtype,
        "resource_id": rid,
        "ordinal": 1,
        "changed": changed,
        "compliant_after": compliant_after,
        "evidence": evidence,
    }


def test_generic_first_observation_is_no_change() -> None:
    state = AgentState()
    logs: list[dict] = []
    item = _generic_item(rtype="windows.service", rid="svc-1", compliant_after=True)
    counts = _apply_resource_transitions(state=state, items=[item], logs=logs)
    assert counts == {}
    assert item["evidence"]["transition"]["event_type"] == "no_change"
    assert logs == []


def test_generic_detects_drift() -> None:
    state = AgentState()
    logs: list[dict] = []

    # First run: compliant
    _apply_resource_transitions(
        state=state,
        items=[_generic_item(rtype="windows.service", rid="svc-1", compliant_after=True)],
        logs=logs,
    )

    # Second run: non-compliant (drifted)
    logs = []
    drifted = _generic_item(rtype="windows.service", rid="svc-1", compliant_after=False)
    counts = _apply_resource_transitions(state=state, items=[drifted], logs=logs)

    assert counts["drifted"] == 1
    assert drifted["evidence"]["transition"]["event_type"] == "drifted"
    assert any(e.get("message") == "resource state transition" for e in logs)


def test_generic_detects_remediation() -> None:
    state = AgentState()
    logs: list[dict] = []

    # First run: non-compliant
    _apply_resource_transitions(
        state=state,
        items=[_generic_item(rtype="windows.registry.value", rid="reg-1", compliant_after=False)],
        logs=logs,
    )

    # Second run: now compliant after agent change
    logs = []
    fixed = _generic_item(
        rtype="windows.registry.value", rid="reg-1", compliant_after=True, changed=True
    )
    counts = _apply_resource_transitions(state=state, items=[fixed], logs=logs)

    assert counts["remediated"] == 1
    assert fixed["evidence"]["transition"]["event_type"] == "remediated"
    assert fixed["evidence"]["transition"]["changed_by_agent"] is True


def test_generic_detects_state_changed_within_compliant() -> None:
    """Fingerprint change within still-compliant state is recorded as state_changed."""
    state = AgentState()
    logs: list[dict] = []

    _apply_resource_transitions(
        state=state,
        items=[
            _generic_item(
                rtype="windows.scheduled_task",
                rid="task-1",
                compliant_after=True,
                validate_result={"state": "Ready", "enabled": True},
            )
        ],
        logs=logs,
    )

    logs = []
    changed = _generic_item(
        rtype="windows.scheduled_task",
        rid="task-1",
        compliant_after=True,
        validate_result={"state": "Running", "enabled": True},
    )
    counts = _apply_resource_transitions(state=state, items=[changed], logs=logs)

    assert counts["state_changed"] == 1
    assert changed["evidence"]["transition"]["event_type"] == "state_changed"


def test_generic_skips_items_with_none_compliant_after() -> None:
    """Items with compliant_after=None (errored/unsupported) are not indexed."""
    state = AgentState()
    logs: list[dict] = []
    item = {
        "resource_type": "windows.service",
        "resource_id": "svc-err",
        "ordinal": 0,
        "changed": False,
        "compliant_after": None,
        "evidence": {},
    }
    counts = _apply_resource_transitions(state=state, items=[item], logs=logs)
    assert counts == {}
    assert state.resource_state_index == {} or "windows.service:svc-err" not in (
        state.resource_state_index or {}
    )


def test_generic_winget_and_generic_coexist_in_index() -> None:
    """Winget and non-winget entries can coexist in the same state index."""
    state = AgentState()
    logs: list[dict] = []

    items = [
        _winget_item(installed=True, version="1.0.0"),
        _generic_item(rtype="windows.service", rid="svc-1", compliant_after=True),
    ]
    _apply_resource_transitions(state=state, items=items, logs=logs)

    index = state.resource_state_index or {}
    assert any("winget.package" in k for k in index)
    assert "windows.service:svc-1" in index


# ---------------------------------------------------------------------------
# observed_before / observed_after in transition evidence
# ---------------------------------------------------------------------------


def test_generic_transition_carries_observed_before_and_after() -> None:
    """Transition evidence includes observed state snapshots for audit diff."""
    state = AgentState()
    logs: list[dict] = []

    before_result = {"value": 0, "compliant": False}
    after_result = {"value": 1, "compliant": True}

    item: dict[str, Any] = {
        "resource_type": "windows.registry.value",
        "resource_id": "reg-audit",
        "ordinal": 1,
        "changed": True,
        "compliant_after": True,
        "evidence": {
            "detect": {"result": before_result, "exit_code": 1},
            "validate": {"result": after_result, "exit_code": 0},
        },
    }
    # Seed prior state so this run shows a transition.
    _apply_resource_transitions(
        state=state,
        items=[
            _generic_item(rtype="windows.registry.value", rid="reg-audit", compliant_after=False)
        ],
        logs=[],
    )
    logs = []
    counts = _apply_resource_transitions(state=state, items=[item], logs=logs)

    assert counts["remediated"] == 1
    transition = item["evidence"]["transition"]
    assert transition["observed_before"] == before_result
    assert transition["observed_after"] == after_result


def test_winget_transition_carries_observed_before_and_after() -> None:
    """Winget transition evidence also includes detect/validate result snapshots."""
    state = AgentState()
    logs: list[dict] = []

    detect_result = {"installed": False, "version": ""}
    validate_result = {"installed": True, "version": "1.0.0"}

    item: dict[str, Any] = {
        "resource_type": "winget.package",
        "resource_id": "microsoft.teams",
        "ordinal": 1,
        "changed": True,
        "evidence": {
            "detect": {
                "requested_package_id": "Microsoft.Teams",
                "installed": False,
                "version": "",
                "result": detect_result,
            },
            "validate": {
                "installed": True,
                "version": "1.0.0",
                "confidence": {"level": "high", "reasons": []},
                "result": validate_result,
            },
        },
    }
    # Seed installed state so transition is "uninstalled→installed"
    _apply_resource_transitions(
        state=state, items=[_winget_item(installed=False, version="")], logs=[]
    )
    logs = []
    counts = _apply_resource_transitions(state=state, items=[item], logs=logs)

    assert counts["installed"] == 1
    transition = item["evidence"]["transition"]
    assert transition["observed_before"] == detect_result
    assert transition["observed_after"] == validate_result


# ---------------------------------------------------------------------------
# State index pruning
# ---------------------------------------------------------------------------


def test_stale_keys_pruned_when_resource_removed_from_policy() -> None:
    """Resources no longer in the current policy are removed from the state index."""
    state = AgentState()
    logs: list[dict] = []

    # First run: two resources
    _apply_resource_transitions(
        state=state,
        items=[
            _generic_item(rtype="windows.service", rid="svc-keep", compliant_after=True),
            _generic_item(rtype="windows.service", rid="svc-remove", compliant_after=True),
        ],
        logs=logs,
    )
    index = state.resource_state_index or {}
    assert "windows.service:svc-keep" in index
    assert "windows.service:svc-remove" in index

    # Second run: svc-remove is gone from policy
    logs = []
    _apply_resource_transitions(
        state=state,
        items=[_generic_item(rtype="windows.service", rid="svc-keep", compliant_after=True)],
        logs=logs,
    )
    index = state.resource_state_index or {}
    assert "windows.service:svc-keep" in index
    assert "windows.service:svc-remove" not in index


def test_indeterminate_result_does_not_prune_existing_state_entry() -> None:
    """Errored resources still in policy should keep their previous transition baseline."""
    state = AgentState()

    _apply_resource_transitions(
        state=state,
        items=[_generic_item(rtype="windows.service", rid="svc-keep", compliant_after=True)],
        logs=[],
    )

    errored_item = {
        "resource_type": "windows.service",
        "resource_id": "svc-keep",
        "ordinal": 1,
        "changed": False,
        "compliant_after": None,
        "evidence": {},
    }
    _apply_resource_transitions(state=state, items=[errored_item], logs=[])

    index = state.resource_state_index or {}
    assert "windows.service:svc-keep" in index

    drifted = _generic_item(rtype="windows.service", rid="svc-keep", compliant_after=False)
    counts = _apply_resource_transitions(state=state, items=[drifted], logs=[])
    assert counts["drifted"] == 1
