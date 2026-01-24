from __future__ import annotations

import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

# Stub Windows-only DPAPI bindings so imports succeed on non-Windows test hosts.
dpapi_stub = types.ModuleType("baseliner_agent.security.dpapi")
dpapi_stub.protect_bytes = lambda b, local_machine=None: b  # type: ignore[attr-defined]
dpapi_stub.unprotect_bytes = lambda b: b  # type: ignore[attr-defined]
sys.modules.setdefault("baseliner_agent.security.dpapi", dpapi_stub)

from baseliner_agent import state as state_module  # noqa: E402


def test_load_prefers_installed_version(monkeypatch, tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"agent_version": "0.2.2-dev"}), encoding="utf-8")

    monkeypatch.setattr(state_module, "get_installed_agent_version", lambda: "0.2.4")

    loaded = state_module.AgentState.load(tmp_path)
    assert loaded.agent_version == "0.2.4"

    loaded.save(tmp_path)
    saved = json.loads(state_file.read_text(encoding="utf-8-sig"))
    assert saved["agent_version"] == "0.2.4"


def test_load_falls_back_to_normalized_stored_version(monkeypatch, tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"agent_version": "0.2.2-dev"}), encoding="utf-8")

    monkeypatch.setattr(state_module, "get_installed_agent_version", lambda: None)

    loaded = state_module.AgentState.load(tmp_path)
    assert loaded.agent_version == "0.2.2"

    loaded.save(tmp_path)
    saved = json.loads(state_file.read_text(encoding="utf-8-sig"))
    assert saved["agent_version"] == "0.2.2"
