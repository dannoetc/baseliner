from __future__ import annotations

import ctypes
import hashlib
import json
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


class _DummyWinDLL:
    def __getattr__(self, _name: str):
        return SimpleNamespace()


def _dummy_windll(*_args, **_kwargs) -> _DummyWinDLL:
    return _DummyWinDLL()


ctypes.WinDLL = _dummy_windll  # type: ignore[misc,assignment,attr-defined]

from baseliner_agent.agent import _hydrate_powershell_script_refs  # noqa: E402
from baseliner_agent.powershell import PowerShellResult  # noqa: E402
from baseliner_agent.resources.winget_package import (  # noqa: E402
    WingetPackageHandler,
    _probe_local_install_footprint,
)
from baseliner_agent.winget import WingetResult  # noqa: E402


def _patch_winget(monkeypatch, *, installed: bool = False) -> dict[str, int | bool]:
    monkeypatch.delenv("BASELINER_DETECT_STRICT_MODE", raising=False)
    state = {
        "installed": installed,
        "installs": 0,
        "upgrades": 0,
        "uninstalls": 0,
        "inventory_lists": 0,
    }

    def fake_list(package_id, source=None, timeout_s=None):
        if state["installed"]:
            return WingetResult(exit_code=0, stdout=f"{package_id} 1.0", stderr="")
        return WingetResult(exit_code=0, stdout="", stderr="")

    def fake_list_in_scope(package_id, source=None, scope="machine", timeout_s=None):
        if state["installed"]:
            return WingetResult(exit_code=0, stdout=f"{package_id} 1.0", stderr="")
        return WingetResult(exit_code=0, stdout="", stderr="")

    def fake_list_packages_in_scope(source=None, scope="machine", timeout_s=None):
        state["inventory_lists"] = state["inventory_lists"] + 1
        if not state["installed"]:
            return WingetResult(exit_code=0, stdout="", stderr="")
        return WingetResult(
            exit_code=0,
            stdout="\n".join(
                [
                    "Contoso App Contoso.App 1.0 winget",
                    "Microsoft Teams Microsoft.Teams 1.0 winget",
                ]
            ),
            stderr="",
        )

    def fake_install(package_id, source=None, version=None, force=False, timeout_s=None):
        state["installed"] = True
        state["installs"] = state["installs"] + 1
        return WingetResult(exit_code=0, stdout="install ok", stderr="")

    def fake_upgrade(package_id, source=None, timeout_s=None):
        state["upgrades"] = state["upgrades"] + 1
        return WingetResult(exit_code=0, stdout="upgrade ok", stderr="")

    def fake_uninstall(package_id, source=None, override=None, timeout_s=None):
        state["uninstalls"] = state["uninstalls"] + 1
        state["installed"] = False
        return WingetResult(exit_code=0, stdout="uninstall ok", stderr="")

    def fake_uninstall_in_scope(
        package_id, source=None, override=None, scope="machine", timeout_s=None
    ):
        state["uninstalls"] = state["uninstalls"] + 1
        state["installed"] = False
        return WingetResult(exit_code=0, stdout=f"uninstall ok ({scope})", stderr="")

    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_package",
        fake_list,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.install_package",
        fake_install,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_package_in_scope",
        fake_list_in_scope,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_packages_in_scope",
        fake_list_packages_in_scope,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.upgrade_package",
        fake_upgrade,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.uninstall_package",
        fake_uninstall,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.uninstall_package_in_scope",
        fake_uninstall_in_scope,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        lambda package_id, **kwargs: (True, "winget", None),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package._run_appx_probe",
        lambda package_id, display_name: {
            "status": "ok",
            "installed": False,
            "matched_count": 0,
            "matches": [],
        },
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package._probe_registry_token_presence",
        lambda package_id, display_name: {
            "status": "ok",
            "installed": False,
            "matched_count": 0,
            "matches": [],
        },
    )
    return state


def test_scripts_not_run_in_audit_mode(monkeypatch):
    state = _patch_winget(monkeypatch, installed=False)

    def fake_run_ps(script, timeout_s):
        raise AssertionError("run_ps should not be called in audit mode")

    monkeypatch.setattr("baseliner_agent.resources.winget_package.run_ps", fake_run_ps)

    handler = WingetPackageHandler()
    res = {
        "id": "pkg",
        "package_id": "Contoso.App",
        "pre_install_script": "Write-Host 'pre'",
        "post_install_script": "Write-Host 'post'",
    }

    result = handler.run(res, ordinal=1, mode="audit")

    assert result.success is False
    assert state["installs"] == 0
    assert "pre_install_script" not in result.item["evidence"]
    assert "post_install_script" not in result.item["evidence"]


def test_pre_and_post_scripts_run_when_remediating(monkeypatch):
    monkeypatch.delenv("BASELINER_DETECT_STRICT_MODE", raising=False)
    state = _patch_winget(monkeypatch, installed=False)
    calls: list[str] = []

    def fake_run_ps(script, timeout_s):
        calls.append(script)
        return PowerShellResult(exit_code=0, stdout="ok", stderr="", engine="pwsh")

    monkeypatch.setattr("baseliner_agent.resources.winget_package.run_ps", fake_run_ps)

    handler = WingetPackageHandler()
    res = {
        "id": "pkg",
        "package_id": "Contoso.App",
        "pre_install_script": "Write-Host 'pre'",
        "post_install_script": "Write-Host 'post'",
    }

    result = handler.run(res, ordinal=1, mode="enforce")

    assert result.success is True
    assert state["installs"] == 1
    script_calls = [call for call in calls if "Write-Host" in call]
    assert script_calls == ["Write-Host 'pre'", "Write-Host 'post'"]
    evidence = result.item["evidence"]
    assert evidence["pre_install_script"]["exit_code"] == 0
    assert evidence["post_install_script"]["exit_code"] == 0
    assert evidence["remediate"]["exit_code"] == 0


def test_pre_script_failure_blocks_winget(monkeypatch):
    state = _patch_winget(monkeypatch, installed=False)

    def fake_run_ps(script, timeout_s):
        return PowerShellResult(exit_code=42, stdout="bad", stderr="boom", engine="pwsh")

    monkeypatch.setattr("baseliner_agent.resources.winget_package.run_ps", fake_run_ps)

    handler = WingetPackageHandler()
    res = {
        "id": "pkg",
        "package_id": "Contoso.App",
        "pre_install_script": "Write-Host 'pre'",
        "post_install_script": "Write-Host 'post'",
    }

    result = handler.run(res, ordinal=1, mode="enforce")

    assert result.success is False
    assert state["installs"] == 0
    evidence = result.item["evidence"]
    assert evidence["pre_install_script"]["exit_code"] == 42
    assert "remediate" not in evidence
    assert result.item["status_remediate"] == "fail"


def test_post_script_failure_marks_failure(monkeypatch):
    state = _patch_winget(monkeypatch, installed=False)
    calls: list[str] = []

    def fake_run_ps(script, timeout_s):
        calls.append(script)
        if "post" in script:
            return PowerShellResult(exit_code=5, stdout="bad", stderr="oops", engine="pwsh")
        return PowerShellResult(exit_code=0, stdout="ok", stderr="", engine="pwsh")

    monkeypatch.setattr("baseliner_agent.resources.winget_package.run_ps", fake_run_ps)

    handler = WingetPackageHandler()
    res = {
        "id": "pkg",
        "package_id": "Contoso.App",
        "pre_install_script": "Write-Host 'pre'",
        "post_install_script": "Write-Host 'post'",
    }

    result = handler.run(res, ordinal=1, mode="enforce")

    assert state["installs"] == 1
    assert result.success is False
    evidence = result.item["evidence"]
    assert evidence["remediate"]["exit_code"] == 0
    assert evidence["post_install_script"]["exit_code"] == 5
    assert result.item["status_remediate"] == "fail"


def test_source_preflight_is_cached_per_handler(monkeypatch):
    _patch_winget(monkeypatch, installed=False)
    calls = {"count": 0}

    def fake_preflight(package_id, **kwargs):
        calls["count"] += 1
        return True, "winget", WingetResult(exit_code=0, stdout="show ok", stderr="")

    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        fake_preflight,
    )

    handler = WingetPackageHandler()
    res = {"id": "pkg", "package_id": "Contoso.App"}

    first = handler.run(res, ordinal=1, mode="audit")
    second = handler.run(res, ordinal=2, mode="audit")

    assert calls["count"] == 1
    assert first.item["evidence"]["source_preflight"]["cache_hit"] is False
    assert second.item["evidence"]["source_preflight"]["cache_hit"] is True


def test_inventory_snapshot_is_reused_across_resources(monkeypatch):
    state = _patch_winget(monkeypatch, installed=True)
    handler = WingetPackageHandler()

    first = handler.run({"id": "pkg-1", "package_id": "Contoso.App"}, ordinal=1, mode="audit")
    second = handler.run({"id": "pkg-2", "package_id": "Contoso.App"}, ordinal=2, mode="audit")

    assert first.success is True
    assert second.success is True
    assert state["inventory_lists"] == 1
    assert first.item["evidence"]["validate"]["reused_detect"] is True
    assert second.item["evidence"]["validate"]["reused_detect"] is True


def test_handler_emits_progress_for_inventory_and_validate(monkeypatch):
    _patch_winget(monkeypatch, installed=True)
    progress: list[dict[str, object]] = []
    handler = WingetPackageHandler(progress_cb=progress.append)

    result = handler.run({"id": "pkg", "package_id": "Contoso.App"}, ordinal=1, mode="audit")

    assert result.success is True
    stages = [entry.get("stage") for entry in progress]
    assert "source_preflight_start" in stages
    assert "detect_inventory_start" in stages
    assert "detect_complete" in stages
    assert "validate_start" in stages
    assert "validate_complete" in stages


def test_local_install_footprint_probe_degrades_without_powershell(monkeypatch):
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.run_ps",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("No PowerShell host found (pwsh.exe or powershell.exe).")
        ),
    )

    payload = _probe_local_install_footprint("Contoso App")

    assert payload == {
        "status": "error",
        "display_name": "Contoso App",
        "error": "No PowerShell host found (pwsh.exe or powershell.exe).",
    }


def test_preflight_timeout_falls_back_to_default_source(monkeypatch):
    _patch_winget(monkeypatch, installed=False)
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        lambda package_id, **kwargs: (
            False,
            None,
            WingetResult(exit_code=124, stdout="", stderr="timeout"),
        ),
    )

    handler = WingetPackageHandler()
    result = handler.run({"id": "pkg", "package_id": "Contoso.App"}, ordinal=1, mode="audit")

    assert result.item["evidence"]["detect"]["source"] == "winget"
    assert result.item["evidence"]["source_preflight"]["timed_out"] is True
    assert result.item["evidence"]["source_preflight"]["resolved_source"] == "winget"


def test_detect_fails_fast_when_resource_budget_is_exhausted(monkeypatch):
    monkeypatch.delenv("BASELINER_DETECT_STRICT_MODE", raising=False)
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.time.monotonic",
        iter([0.0, 31.0]).__next__,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        lambda package_id, **kwargs: (
            True,
            "winget",
            WingetResult(exit_code=0, stdout="show ok", stderr=""),
        ),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_packages_in_scope",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("list_packages_in_scope should not run")
        ),
    )

    handler = WingetPackageHandler()
    result = handler.run(
        {
            "id": "pkg",
            "package_id": "Contoso.App",
            "execution_timeout_seconds": 30,
        },
        ordinal=1,
        mode="enforce",
    )

    assert result.success is False
    assert result.item["error"]["type"] == "timeout"
    assert "resource wall-clock budget exhausted" in result.item["error"]["detail"]


def test_script_library_refs_fetch_and_execute(monkeypatch, tmp_path):
    monkeypatch.delenv("BASELINER_DETECT_STRICT_MODE", raising=False)
    state = _patch_winget(monkeypatch, installed=False)
    script_body = "Write-Host 'from library'"
    sha = hashlib.sha256(script_body.encode("utf-8")).hexdigest()
    script_id = str(uuid.uuid4())

    class DummyResp(SimpleNamespace):
        def __init__(self, data, status_code=200, headers=None):
            self.data = data
            self.status_code = status_code
            self.headers = headers or {}

    class DummyClient:
        def request_json(self, method, url, **kwargs):
            assert url.endswith(f"/script-library/{script_id}/body")
            return DummyResp({"body": script_body, "sha256": sha}, status_code=200)

    run_log = tmp_path / "run.log"
    run_log.write_text("", encoding="utf-8")

    resources = [
        {
            "type": "winget.package",
            "package_id": "Contoso.App",
            "pre_install_ref": {"id": script_id, "kind": "pre_install", "sha256": sha},
        }
    ]
    hydrated = _hydrate_powershell_script_refs(
        resources,
        state_dir=tmp_path,
        server="https://example",
        client=DummyClient(),
        run_log=run_log,
        local_run_id="run-1",
        http_log_fn=None,
    )
    res = hydrated[0]
    assert res["pre_install_script"] == script_body

    def fake_run_ps(script, timeout_s):
        return PowerShellResult(exit_code=0, stdout="ok", stderr="", engine="pwsh")

    monkeypatch.setattr("baseliner_agent.resources.winget_package.run_ps", fake_run_ps)

    handler = WingetPackageHandler()
    result = handler.run(res, ordinal=1, mode="enforce")

    assert result.success is True
    assert state["installs"] == 1
    assert result.item["evidence"]["pre_install_script"]["sha256"] == sha


def test_script_library_ref_sha_mismatch_blocks(monkeypatch, tmp_path):
    state = _patch_winget(monkeypatch, installed=False)
    script_body = "Write-Host 'from library'"
    actual_sha = hashlib.sha256(script_body.encode("utf-8")).hexdigest()
    script_id = str(uuid.uuid4())

    class DummyResp(SimpleNamespace):
        def __init__(self, data, status_code=200, headers=None):
            self.data = data
            self.status_code = status_code
            self.headers = headers or {}

    class DummyClient:
        def request_json(self, method, url, **kwargs):
            return DummyResp({"body": script_body, "sha256": actual_sha}, status_code=200)

    run_log = tmp_path / "run.log"
    run_log.write_text("", encoding="utf-8")

    resources = [
        {
            "type": "winget.package",
            "package_id": "Contoso.App",
            "pre_install_ref": {"id": script_id, "kind": "pre_install", "sha256": "0" * 64},
        }
    ]
    hydrated = _hydrate_powershell_script_refs(
        resources,
        state_dir=tmp_path,
        server="https://example",
        client=DummyClient(),
        run_log=run_log,
        local_run_id="run-2",
        http_log_fn=None,
    )
    res = hydrated[0]
    assert "pre_install_ref_error" in res

    run_calls: list[str] = []

    def fake_run_ps(script, timeout_s):
        run_calls.append(script)
        return PowerShellResult(exit_code=0, stdout="ok", stderr="", engine="pwsh")

    monkeypatch.setattr("baseliner_agent.resources.winget_package.run_ps", fake_run_ps)

    handler = WingetPackageHandler()
    result = handler.run(res, ordinal=1, mode="enforce")

    assert result.success is False
    assert state["installs"] == 0
    assert not run_calls
    evidence = result.item["evidence"]
    assert evidence["pre_install_script"]["error"]


def test_detects_stale_registration_as_not_installed(monkeypatch):
    def fake_list_packages_in_scope(source=None, scope="machine", timeout_s=None):
        return WingetResult(
            exit_code=0,
            stdout="Mozilla Firefox (x64 en-US) Mozilla.Firefox 146.0 winget",
            stderr="",
        )

    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_packages_in_scope",
        fake_list_packages_in_scope,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        lambda package_id, **kwargs: (True, "winget", None),
    )

    def fake_run_ps(script, timeout_s):
        if "BASELINER_FOOTPRINT_DISPLAY_NAME" in script:
            payload = {
                "status": "ok",
                "display_name": "Mozilla Firefox (x64 en-US)",
                "matched_count": 1,
                "orphaned": True,
                "matches": [
                    {
                        "display_name": "Mozilla Firefox (x64 en-US)",
                        "has_probe": True,
                        "all_probe_paths_missing": True,
                        "probes": [
                            {
                                "source": "display_icon",
                                "path": "C:\\Program Files\\Mozilla Firefox\\firefox.exe",
                                "exists": False,
                            }
                        ],
                    }
                ],
            }
            return PowerShellResult(
                exit_code=0,
                stdout=json.dumps(payload),
                stderr="",
                engine="pwsh",
            )
        return PowerShellResult(exit_code=0, stdout="", stderr="", engine="pwsh")

    monkeypatch.setattr("baseliner_agent.resources.winget_package.run_ps", fake_run_ps)

    handler = WingetPackageHandler()
    result = handler.run(
        {"id": "mozilla.firefox", "package_id": "Mozilla.Firefox", "ensure": "present"},
        ordinal=1,
        mode="audit",
    )

    assert result.success is False
    detect = result.item["evidence"]["detect"]
    validate = result.item["evidence"]["validate"]
    assert detect["installed"] is False
    assert detect["stale_registration_detected"] is True
    assert validate["installed"] is False
    assert validate["stale_registration_detected"] is True
    assert result.item["error"]["type"] == "stale_registration_detected_after"


def test_orphaned_is_suppressed_when_install_location_exists(monkeypatch):
    def fake_list_packages_in_scope(source=None, scope="machine", timeout_s=None):
        return WingetResult(
            exit_code=0,
            stdout="Adobe Acrobat Reader (64-bit) Adobe.Acrobat.Reader.64-bit 25.001.20982 winget",
            stderr="",
        )

    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_packages_in_scope",
        fake_list_packages_in_scope,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        lambda package_id, **kwargs: (True, "winget", None),
    )

    def fake_run_ps(script, timeout_s):
        if "BASELINER_FOOTPRINT_DISPLAY_NAME" in script:
            payload = {
                "status": "ok",
                "display_name": "Adobe Acrobat Reader (64-bit)",
                "matched_count": 1,
                "orphaned": True,
                "matches": [
                    {
                        "display_name": "Adobe Acrobat Reader (64-bit)",
                        "install_location": "C:\\Program Files\\Adobe\\Acrobat DC",
                        "install_location_exists": True,
                        "install_location_has_exe": False,
                        "has_probe": True,
                        "all_probe_paths_missing": True,
                        "probes": [],
                    }
                ],
            }
            return PowerShellResult(
                exit_code=0,
                stdout=json.dumps(payload),
                stderr="",
                engine="pwsh",
            )
        return PowerShellResult(exit_code=0, stdout="", stderr="", engine="pwsh")

    monkeypatch.setattr("baseliner_agent.resources.winget_package.run_ps", fake_run_ps)

    handler = WingetPackageHandler()
    result = handler.run(
        {
            "id": "adobe.acrobat.reader.64-bit",
            "package_id": "Adobe.Acrobat.Reader.64-bit",
            "ensure": "present",
        },
        ordinal=1,
        mode="audit",
    )

    assert result.success is True
    detect = result.item["evidence"]["detect"]
    validate = result.item["evidence"]["validate"]
    assert detect["installed"] is True
    assert detect["stale_registration_detected"] is False
    assert validate["installed"] is True
    assert validate["stale_registration_detected"] is False


def test_uninstall_retries_and_succeeds_when_enabled(monkeypatch):
    state = {"installed": True, "uninstalls": 0}

    def fake_list_in_scope(package_id, source=None, scope="machine", timeout_s=None):
        if state["installed"]:
            return WingetResult(exit_code=0, stdout=f"{package_id} 1.0", stderr="")
        return WingetResult(exit_code=0, stdout="", stderr="")

    def fake_uninstall_in_scope(
        package_id, source=None, override=None, scope="machine", timeout_s=None
    ):
        state["uninstalls"] = state["uninstalls"] + 1
        if state["uninstalls"] == 1:
            return WingetResult(
                exit_code=124,
                stdout="",
                stderr="timeout after 10s; killed process tree pid=1234",
            )
        state["installed"] = False
        return WingetResult(exit_code=0, stdout="uninstall ok", stderr="")

    monkeypatch.setenv("BASELINER_UNINSTALL_HARDENING_ENABLED", "1")
    monkeypatch.setattr("baseliner_agent.uninstall_hardening.time.sleep", lambda _s: None)
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_packages_in_scope",
        lambda source=None, scope="machine", timeout_s=None: fake_list_in_scope(
            "Contoso.App",
            source=source,
            scope=scope,
            timeout_s=timeout_s,
        ),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.uninstall_package_in_scope",
        fake_uninstall_in_scope,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        lambda package_id, **kwargs: (True, "winget", None),
    )

    handler = WingetPackageHandler()
    result = handler.run(
        {
            "id": "pkg",
            "package_id": "Contoso.App",
            "ensure": "absent",
            "uninstall_retry_max_attempts": 2,
            "uninstall_retry_backoff_seconds": 1,
            "uninstall_retry_jitter_seconds": 0,
        },
        ordinal=1,
        mode="enforce",
    )

    assert result.success is True
    assert state["uninstalls"] >= 2
    summary = result.item["evidence"]["uninstall_summary"]
    assert summary["attempts_total"] >= 2
    assert summary["final_exit_code"] == 0
    assert summary["hardening_enabled"] is True
    assert set(summary["scopes"]) == {"machine", "user"}


def test_uninstall_retry_exhausted_sets_error_type(monkeypatch):
    def fake_list_in_scope(package_id, source=None, scope="machine", timeout_s=None):
        return WingetResult(exit_code=0, stdout=f"{package_id} 1.0", stderr="")

    def fake_uninstall_in_scope(
        package_id, source=None, override=None, scope="machine", timeout_s=None
    ):
        return WingetResult(exit_code=1, stdout="", stderr="installer busy")

    monkeypatch.setenv("BASELINER_UNINSTALL_HARDENING_ENABLED", "1")
    monkeypatch.setattr("baseliner_agent.uninstall_hardening.time.sleep", lambda _s: None)
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_packages_in_scope",
        lambda source=None, scope="machine", timeout_s=None: fake_list_in_scope(
            "Contoso.App",
            source=source,
            scope=scope,
            timeout_s=timeout_s,
        ),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.uninstall_package_in_scope",
        fake_uninstall_in_scope,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        lambda package_id, **kwargs: (True, "winget", None),
    )

    handler = WingetPackageHandler()
    result = handler.run(
        {
            "id": "pkg",
            "package_id": "Contoso.App",
            "ensure": "absent",
            "uninstall_retry_max_attempts": 2,
            "uninstall_retry_backoff_seconds": 1,
            "uninstall_retry_jitter_seconds": 0,
        },
        ordinal=1,
        mode="enforce",
    )

    assert result.success is False
    assert result.item["error"]["type"] == "uninstall_retry_exhausted"
    summary = result.item["evidence"]["uninstall_summary"]
    assert summary["attempts_total"] >= 2
    assert summary["exhausted_retries"] is True
    assert set(summary["scopes"]) == {"machine", "user"}


def test_present_shadow_mode_emits_signal_warning_when_corroboration_missing(monkeypatch):
    state = _patch_winget(monkeypatch, installed=True)
    monkeypatch.delenv("BASELINER_DETECT_STRICT_MODE", raising=False)
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package._run_appx_probe",
        lambda package_id, display_name: {
            "status": "ok",
            "installed": False,
            "matched_count": 0,
            "matches": [],
        },
    )

    handler = WingetPackageHandler()
    result = handler.run(
        {"id": "pkg", "package_id": "Contoso.App", "ensure": "present"},
        ordinal=1,
        mode="enforce",
    )

    assert result.success is True
    validate = result.item["evidence"]["validate"]
    assert validate["strict_mode"] == "shadow"
    assert validate["signals"]["two_signal_satisfied"] is False
    assert validate["signal_warning"] == "weak_install_signals_shadow_mode"
    assert state["installs"] == 0


def test_present_enforce_mode_fails_when_corroboration_missing(monkeypatch):
    _patch_winget(monkeypatch, installed=True)
    monkeypatch.setenv("BASELINER_DETECT_STRICT_MODE", "enforce")
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package._run_appx_probe",
        lambda package_id, display_name: {
            "status": "ok",
            "installed": False,
            "matched_count": 0,
            "matches": [],
        },
    )

    handler = WingetPackageHandler()
    result = handler.run(
        {"id": "pkg", "package_id": "Contoso.App", "ensure": "present"},
        ordinal=1,
        mode="enforce",
    )

    assert result.success is False
    assert result.item["error"]["type"] == "insufficient_install_signals_after"
    validate = result.item["evidence"]["validate"]
    assert validate["strict_mode"] == "enforce"
    assert validate["signals"]["two_signal_satisfied"] is False
    assert validate["signal_error"] == "insufficient_install_signals_enforce_mode"


def test_present_enforce_mode_passes_with_appx_corroboration(monkeypatch):
    _patch_winget(monkeypatch, installed=True)
    monkeypatch.setenv("BASELINER_DETECT_STRICT_MODE", "enforce")
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package._run_appx_probe",
        lambda package_id, display_name: {
            "status": "ok",
            "installed": True,
            "matched_count": 1,
            "matches": [{"name": "MSTeams", "package_full_name": "MSTeams_1.0_x64__8wekyb3d8bbwe"}],
        },
    )

    handler = WingetPackageHandler()
    result = handler.run(
        {"id": "microsoft.teams", "package_id": "Microsoft.Teams", "ensure": "present"},
        ordinal=1,
        mode="enforce",
    )

    assert result.success is True
    validate = result.item["evidence"]["validate"]
    assert validate["strict_mode"] == "enforce"
    assert validate["signals"]["two_signal_satisfied"] is True


def test_absent_detects_user_scope_install_and_uninstalls(monkeypatch):
    calls: list[tuple[str, str]] = []
    state = {"user_installed": True}

    def fake_list_in_scope(package_id, source=None, scope="machine", timeout_s=None):
        if scope == "user" and state["user_installed"]:
            return WingetResult(exit_code=0, stdout=f"{package_id} 25.3.0", stderr="")
        return WingetResult(exit_code=0, stdout="", stderr="")

    def fake_uninstall_in_scope(
        package_id, source=None, override=None, scope="machine", timeout_s=None
    ):
        calls.append(("uninstall", scope))
        if scope == "user":
            state["user_installed"] = False
        return WingetResult(exit_code=0, stdout=f"uninstall ok ({scope})", stderr="")

    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_packages_in_scope",
        lambda source=None, scope="machine", timeout_s=None: fake_list_in_scope(
            "DBeaver.DBeaver.Community",
            source=source,
            scope=scope,
            timeout_s=timeout_s,
        ),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.uninstall_package_in_scope",
        fake_uninstall_in_scope,
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        lambda package_id, **kwargs: (True, "winget", None),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package._run_appx_probe",
        lambda package_id, display_name: {
            "status": "ok",
            "installed": False,
            "matched_count": 0,
            "matches": [],
        },
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package._probe_registry_token_presence",
        lambda package_id, display_name: {"status": "ok", "installed": False, "matched_count": 0},
    )

    handler = WingetPackageHandler()
    result = handler.run(
        {
            "id": "dbeaver.dbeaver.community",
            "package_id": "DBeaver.DBeaver.Community",
            "ensure": "absent",
        },
        ordinal=1,
        mode="enforce",
    )

    assert result.success is True
    assert ("uninstall", "user") in calls
    detect_scopes = result.item["evidence"]["detect"]["scopes"]
    assert any(s.get("scope") == "user" and s.get("installed") is True for s in detect_scopes)


def test_absent_uses_registry_token_fallback_when_scope_checks_miss(monkeypatch):
    def fake_list_in_scope(package_id, source=None, scope="machine", timeout_s=None):
        return WingetResult(exit_code=0, stdout="", stderr="")

    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.list_packages_in_scope",
        lambda source=None, scope="machine", timeout_s=None: fake_list_in_scope(
            "DBeaver.DBeaver.Community",
            source=source,
            scope=scope,
            timeout_s=timeout_s,
        ),
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package._probe_registry_token_presence",
        lambda package_id, display_name: {
            "status": "ok",
            "installed": True,
            "matched_count": 1,
            "tokens": ["DBeaver"],
            "matches": [{"display_name": "DBeaver 25.3.0 (current user)"}],
        },
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.winget_package.package_id_exists_ex",
        lambda package_id, **kwargs: (True, "winget", None),
    )

    handler = WingetPackageHandler()
    result = handler.run(
        {
            "id": "dbeaver.dbeaver.community",
            "package_id": "DBeaver.DBeaver.Community",
            "ensure": "absent",
        },
        ordinal=1,
        mode="audit",
    )

    assert result.success is False
    detect_scopes = result.item["evidence"]["detect"]["scopes"]
    assert any(
        s.get("scope") == "registry_token" and s.get("installed") is True for s in detect_scopes
    )
