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

    monkeypatch.setattr(state_module, "get_installed_agent_version", lambda: "0.3.1")

    loaded = state_module.AgentState.load(tmp_path)
    assert loaded.agent_version == "0.3.1"

    loaded.save(tmp_path)
    saved = json.loads(state_file.read_text(encoding="utf-8-sig"))
    assert saved["agent_version"] == "0.3.1"


def test_load_falls_back_to_normalized_stored_version(monkeypatch, tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"agent_version": "0.2.2-dev"}), encoding="utf-8")

    monkeypatch.setattr(state_module, "get_installed_agent_version", lambda: None)

    loaded = state_module.AgentState.load(tmp_path)
    assert loaded.agent_version == "0.2.2"

    loaded.save(tmp_path)
    saved = json.loads(state_file.read_text(encoding="utf-8-sig"))
    assert saved["agent_version"] == "0.2.2"


def test_get_installed_version_falls_back_to_package_version(monkeypatch) -> None:
    def _raise_package_not_found(_: str) -> str:
        raise state_module.importlib.metadata.PackageNotFoundError

    monkeypatch.setattr(state_module.importlib.metadata, "version", _raise_package_not_found)
    assert state_module.get_installed_agent_version() == state_module.normalize_version(
        state_module.PACKAGE_VERSION
    )


def test_get_installed_version_prefers_embedded_version_for_frozen_runtime(monkeypatch) -> None:
    monkeypatch.setattr(state_module.sys, "frozen", True, raising=False)
    monkeypatch.setattr(
        state_module.importlib.metadata,
        "version",
        lambda _dist: "0.1.0",
    )
    assert state_module.get_installed_agent_version() == state_module.normalize_version(
        state_module.PACKAGE_VERSION
    )


def test_load_recovers_from_corrupt_state_with_backup(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    backup_file = tmp_path / "state.json.bak"

    state_file.write_bytes(b"\x00\x00\x00\x00")
    backup_file.write_text(json.dumps({"device_id": "dev-123"}), encoding="utf-8")

    loaded = state_module.AgentState.load(tmp_path)

    assert loaded.device_id == "dev-123"
    assert loaded.state_file_status == "recovered"
    assert loaded.state_file_last_recovery_source == "backup"
    assert loaded.state_file_last_error is not None
    assert any(tmp_path.glob("state.json.bad-*"))


def test_load_resets_on_corrupt_state_without_backup(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_bytes(b"\x00\x00\x00\x00")

    loaded = state_module.AgentState.load(tmp_path)

    assert loaded.device_id is None
    assert loaded.state_file_status == "reset"
    assert loaded.state_file_last_recovery_source is None
    assert loaded.state_file_last_error is not None
    assert any(tmp_path.glob("state.json.bad-*"))


def test_subsystem_status_persists_and_tracks_failures(tmp_path: Path) -> None:
    st = state_module.AgentState()
    st.record_subsystem_error("queue_flush", "network down")
    st.save(tmp_path)

    loaded = state_module.AgentState.load(tmp_path)
    assert loaded.subsystem_status["queue_flush"]["status"] == "error"
    assert loaded.subsystem_status["queue_flush"]["failure_count"] == 1

    loaded.clear_subsystem_error("queue_flush")
    loaded.save(tmp_path)

    reloaded = state_module.AgentState.load(tmp_path)
    assert reloaded.subsystem_status["queue_flush"]["status"] == "ok"
    assert reloaded.subsystem_status["queue_flush"]["failure_count"] == 1
