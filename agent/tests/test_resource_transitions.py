from __future__ import annotations

import sys
import types
from pathlib import Path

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
