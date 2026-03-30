from __future__ import annotations

import ctypes
import sys
import types
from types import SimpleNamespace


class _DummyWinDLL:
    def __getattr__(self, name: str):
        return None


def _dummy_windll(*_args, **_kwargs) -> _DummyWinDLL:
    return _DummyWinDLL()


ctypes.WinDLL = _dummy_windll  # type: ignore[misc,assignment,attr-defined]

dpapi_stub = types.ModuleType("baseliner_agent.security.dpapi")
dpapi_stub.protect_bytes = lambda b, local_machine=None: b  # type: ignore[attr-defined]
dpapi_stub.unprotect_bytes = lambda b: b  # type: ignore[attr-defined]
sys.modules.setdefault("baseliner_agent.security.dpapi", dpapi_stub)

from baseliner_agent.resources.registry import default_handlers  # noqa: E402
from baseliner_agent.resources.windows_resources import (  # noqa: E402
    WindowsAuditPolicyHandler,
    WindowsBitLockerVolumeHandler,
    WindowsDefenderPreferenceHandler,
    WindowsFeatureHandler,
    WindowsFirewallProfileHandler,
    WindowsFirewallRuleHandler,
    WindowsLocalGroupHandler,
    WindowsScheduledTaskHandler,
    WindowsLocalGroupMemberHandler,
    WindowsLocalUserHandler,
    WindowsRegistryKeyHandler,
    WindowsRegistryValueHandler,
    WindowsServiceHandler,
    WindowsUserRightsAssignmentHandler,
)


class _Result(SimpleNamespace):
    engine: str = "stub"
    stdout: str = ""
    stderr: str = ""


def test_windows_registry_handler_enforce_remediates(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(exit_code=1, stdout='{"compliant":false}'),
            _Result(exit_code=0, stdout='{"changed":true}'),
            _Result(exit_code=0, stdout='{"compliant":true}'),
        ]
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: next(sequence),
    )

    handler = WindowsRegistryValueHandler()
    result = handler.run(
        {
            "id": "reg-1",
            "hive": "HKLM",
            "key_path": r"SOFTWARE\Baseliner",
            "value_name": "DisableGuest",
            "value_type": "DWord",
            "data": 1,
            "ensure": "present",
        },
        ordinal=0,
        mode="enforce",
    )

    assert result.success is True
    assert result.item["changed"] is True
    assert result.item["status_detect"] == "fail"
    assert result.item["status_remediate"] == "ok"
    assert result.item["status_validate"] == "ok"


def test_windows_service_handler_audit_reports_non_compliance(monkeypatch) -> None:
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: _Result(exit_code=1, stdout='{"compliant":false}'),
    )

    handler = WindowsServiceHandler()
    result = handler.run(
        {
            "id": "svc-1",
            "service_name": "Spooler",
            "state": "stopped",
            "startup_type": "disabled",
            "ensure": "present",
        },
        ordinal=1,
        mode="audit",
    )

    assert result.success is False
    assert result.item["status_detect"] == "fail"
    assert result.item["status_remediate"] == "skipped"
    assert result.item["status_validate"] == "skipped"


def test_windows_feature_handler_already_compliant(monkeypatch) -> None:
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: _Result(exit_code=0, stdout='{"compliant":true}'),
    )

    handler = WindowsFeatureHandler()
    result = handler.run(
        {
            "id": "feat-1",
            "feature_name": "SMB1Protocol",
            "ensure": "absent",
        },
        ordinal=2,
        mode="enforce",
    )

    assert result.success is True
    assert result.item["changed"] is False
    assert result.item["status_detect"] == "ok"
    assert result.item["status_remediate"] == "skipped"
    assert result.item["status_validate"] == "skipped"


def test_windows_local_user_handler_missing_username_fails() -> None:
    handler = WindowsLocalUserHandler()
    result = handler.run({"id": "local-user-1"}, ordinal=3, mode="enforce")

    assert result.success is False
    assert result.item["status_detect"] == "fail"
    assert result.item["error"]["type"] == "invalid_resource"


def test_default_handlers_include_windows_resources() -> None:
    handlers = default_handlers()
    assert "windows.registry.value" in handlers
    assert "windows.service" in handlers
    assert "windows.feature" in handlers
    assert "windows.local_user" in handlers
    assert "windows.local_group_member" in handlers
    assert "windows.firewall.rule" in handlers
    assert "windows.defender.preference" in handlers
    assert "windows.registry.key" in handlers
    assert "windows.local_group" in handlers
    assert "windows.bitlocker.volume" in handlers
    assert "windows.audit_policy" in handlers
    assert "windows.firewall.profile" in handlers
    assert "windows.user_rights_assignment" in handlers


def test_windows_local_group_member_handler_enforce_remediates(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(exit_code=1, stdout='{"present":false,"compliant":false}'),
            _Result(exit_code=0, stdout='{"changed":true}'),
            _Result(exit_code=0, stdout='{"present":true,"compliant":true}'),
        ]
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: next(sequence),
    )

    handler = WindowsLocalGroupMemberHandler()
    result = handler.run(
        {
            "id": "grp-member-1",
            "group_name": "Administrators",
            "member_name": "helpdesk",
            "ensure": "present",
        },
        ordinal=4,
        mode="enforce",
    )

    assert result.success is True
    assert result.item["status_detect"] == "fail"
    assert result.item["status_remediate"] == "ok"
    assert result.item["status_validate"] == "ok"


def test_windows_local_group_member_handler_missing_fields_fails() -> None:
    handler = WindowsLocalGroupMemberHandler()
    result = handler.run({"id": "grp-member-bad"}, ordinal=5, mode="enforce")
    assert result.success is False
    assert result.item["error"]["type"] == "invalid_resource"


def test_windows_firewall_rule_handler_enforce_remediates(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(exit_code=1, stdout='{"exists":false,"compliant":false}'),
            _Result(exit_code=0, stdout='{"changed":true}'),
            _Result(exit_code=0, stdout='{"exists":true,"compliant":true}'),
        ]
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: next(sequence),
    )
    handler = WindowsFirewallRuleHandler()
    result = handler.run(
        {
            "id": "fw-1",
            "rule_name": "Baseliner Allow 443",
            "direction": "inbound",
            "action": "allow",
            "protocol": "tcp",
            "local_port": "443",
            "ensure": "present",
        },
        ordinal=6,
        mode="enforce",
    )
    assert result.success is True
    assert result.item["status_validate"] == "ok"


def test_windows_defender_preference_handler_audit_noncompliant(monkeypatch) -> None:
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: _Result(exit_code=1, stdout='{"compliant":false}'),
    )
    handler = WindowsDefenderPreferenceHandler()
    result = handler.run(
        {
            "id": "defender-1",
            "setting_name": "DisableRealtimeMonitoring",
            "value": False,
            "ensure": "present",
        },
        ordinal=7,
        mode="audit",
    )
    assert result.success is False
    assert result.item["status_detect"] == "fail"
    assert result.item["status_remediate"] == "skipped"


def test_windows_registry_key_handler_enforce_remediates(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(exit_code=1, stdout='{"exists":false,"compliant":false}'),
            _Result(exit_code=0, stdout='{"changed":true}'),
            _Result(exit_code=0, stdout='{"exists":true,"compliant":true}'),
        ]
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: next(sequence),
    )
    handler = WindowsRegistryKeyHandler()
    result = handler.run(
        {
            "id": "reg-key-1",
            "hive": "HKLM",
            "key_path": r"SOFTWARE\Baseliner\Compliance",
            "ensure": "present",
        },
        ordinal=8,
        mode="enforce",
    )
    assert result.success is True
    assert result.item["status_validate"] == "ok"


def test_windows_local_group_handler_absent_audit_noncompliant(monkeypatch) -> None:
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: _Result(exit_code=1, stdout='{"exists":true,"compliant":false}'),
    )
    handler = WindowsLocalGroupHandler()
    result = handler.run(
        {
            "id": "group-legacy",
            "group_name": "LegacyAdmins",
            "ensure": "absent",
        },
        ordinal=9,
        mode="audit",
    )
    assert result.success is False
    assert result.item["status_detect"] == "fail"


def test_windows_local_group_handler_absent_retries_then_succeeds(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(exit_code=1, stdout='{"exists":true,"compliant":false}'),
            _Result(exit_code=1, stdout='{"changed":false}', stderr="busy"),
            _Result(exit_code=0, stdout='{"changed":true}'),
            _Result(exit_code=0, stdout='{"exists":false,"compliant":true}'),
        ]
    )
    monkeypatch.setenv("BASELINER_UNINSTALL_HARDENING_ENABLED", "1")
    monkeypatch.setattr("baseliner_agent.uninstall_hardening.time.sleep", lambda _s: None)
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: next(sequence),
    )

    handler = WindowsLocalGroupHandler()
    result = handler.run(
        {
            "id": "group-legacy",
            "group_name": "LegacyAdmins",
            "ensure": "absent",
            "uninstall_retry_max_attempts": 2,
            "uninstall_retry_backoff_seconds": 1,
            "uninstall_retry_jitter_seconds": 0,
        },
        ordinal=10,
        mode="enforce",
    )
    assert result.success is True
    summary = result.item["evidence"]["uninstall_summary"]
    assert summary["attempts_total"] == 2
    assert summary["final_exit_code"] == 0


def test_windows_bitlocker_volume_handler_enforce_remediates(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(exit_code=1, stdout='{"protection_status":"Off","compliant":false}'),
            _Result(exit_code=0, stdout='{"changed":true}'),
            _Result(exit_code=0, stdout='{"protection_status":"On","compliant":true}'),
        ]
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: next(sequence),
    )
    handler = WindowsBitLockerVolumeHandler()
    result = handler.run(
        {
            "id": "bitlocker-c",
            "mount_point": "C:",
            "protection_status": "on",
            "min_encryption_percentage": 95,
            "ensure": "present",
        },
        ordinal=10,
        mode="enforce",
    )
    assert result.success is True
    assert result.item["status_validate"] == "ok"


def test_windows_audit_policy_handler_audit_noncompliant(monkeypatch) -> None:
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: _Result(
            exit_code=1, stdout='{"current":"no_auditing","compliant":false}'
        ),
    )
    handler = WindowsAuditPolicyHandler()
    result = handler.run(
        {
            "id": "audit-logon",
            "subcategory": "Logon",
            "setting": "success_and_failure",
            "ensure": "present",
        },
        ordinal=11,
        mode="audit",
    )
    assert result.success is False
    assert result.item["status_detect"] == "fail"
    assert result.item["status_remediate"] == "skipped"


def test_windows_firewall_profile_handler_enforce_remediates(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(exit_code=1, stdout='{"profile":"domain","compliant":false}'),
            _Result(exit_code=0, stdout='{"changed":true}'),
            _Result(exit_code=0, stdout='{"profile":"domain","compliant":true}'),
        ]
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: next(sequence),
    )
    handler = WindowsFirewallProfileHandler()
    result = handler.run(
        {
            "id": "fw-profile-domain",
            "profile": "domain",
            "enabled": True,
            "ensure": "present",
        },
        ordinal=12,
        mode="enforce",
    )
    assert result.success is True
    assert result.item["status_validate"] == "ok"


def test_windows_user_rights_assignment_handler_missing_principals_fails() -> None:
    handler = WindowsUserRightsAssignmentHandler()
    result = handler.run(
        {
            "id": "rights-deny-rdp",
            "right_name": "SeDenyRemoteInteractiveLogonRight",
            "ensure": "present",
        },
        ordinal=13,
        mode="enforce",
    )
    assert result.success is False
    assert result.item["error"]["type"] == "invalid_resource"


def test_windows_user_rights_assignment_normalizes_named_principals_to_sids(monkeypatch) -> None:
    scripts: list[str] = []
    sequence = iter(
        [
            _Result(
                exit_code=1,
                stdout='{"right_name":"SeDenyRemoteInteractiveLogonRight","current":[],"desired":["Guests"],"compliant":false}',
            ),
            _Result(exit_code=0, stdout='{"changed":true,"command_exit_code":0}'),
            _Result(
                exit_code=0,
                stdout='{"right_name":"SeDenyRemoteInteractiveLogonRight","current":["*S-1-5-32-546"],"desired":["Guests"],"compliant":true}',
            ),
        ]
    )

    def _fake_run_ps(script, timeout_s):
        scripts.append(script)
        return next(sequence)

    monkeypatch.setattr("baseliner_agent.resources.windows_resources.run_ps", _fake_run_ps)

    handler = WindowsUserRightsAssignmentHandler()
    result = handler.run(
        {
            "id": "rights-deny-rdp",
            "right_name": "SeDenyRemoteInteractiveLogonRight",
            "principals": ["Guests"],
            "ensure": "present",
        },
        ordinal=14,
        mode="enforce",
    )

    assert result.success is True
    assert result.item["status_validate"] == "ok"
    assert any("Resolve-PrincipalCanonical" in script for script in scripts)
    assert any("Resolve-PrincipalInfValue" in script for script in scripts)
    assert any("TrimStart('*')" in script for script in scripts)


# ---------------------------------------------------------------------------
# WindowsScheduledTaskHandler
# ---------------------------------------------------------------------------


def test_scheduled_task_handler_already_compliant(monkeypatch) -> None:
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: _Result(
            exit_code=0,
            stdout='{"task_name":"Foo","task_path":"\\\\","exists":true,"state":"Ready","enabled":true,"reasons":[],"compliant":true}',
        ),
    )

    handler = WindowsScheduledTaskHandler()
    result = handler.run(
        {"id": "task-foo", "task_name": "Foo", "ensure": "present"},
        ordinal=0,
        mode="audit",
    )

    assert result.success is True
    assert result.item["status_detect"] == "ok"
    assert result.item["status_remediate"] == "skipped"
    assert result.item["changed"] is False


def test_scheduled_task_handler_audit_non_compliant_task_enabled(monkeypatch) -> None:
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: _Result(
            exit_code=1,
            stdout='{"task_name":"Telemetry","task_path":"\\\\","exists":true,"state":"Ready","enabled":true,"reasons":["task_enabled"],"compliant":false}',
        ),
    )

    handler = WindowsScheduledTaskHandler()
    result = handler.run(
        {
            "id": "task-telemetry",
            "task_name": "Telemetry",
            "ensure": "present",
            "enabled": False,
        },
        ordinal=1,
        mode="audit",
    )

    assert result.success is False
    assert result.item["status_detect"] == "fail"
    assert result.item["status_remediate"] == "skipped"
    detect_result = result.item["evidence"]["detect"]["result"]
    assert detect_result is not None
    assert "task_enabled" in detect_result["reasons"]


def test_scheduled_task_handler_enforce_disables_task(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(
                exit_code=1,
                stdout='{"task_name":"Telemetry","task_path":"\\\\","exists":true,"state":"Ready","enabled":true,"reasons":["task_enabled"],"compliant":false}',
            ),
            _Result(exit_code=0, stdout='{"changed":true,"action":"disable"}'),
            _Result(
                exit_code=0,
                stdout='{"task_name":"Telemetry","task_path":"\\\\","exists":true,"state":"Disabled","enabled":false,"reasons":[],"compliant":true}',
            ),
        ]
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: next(sequence),
    )

    handler = WindowsScheduledTaskHandler()
    result = handler.run(
        {
            "id": "task-telemetry",
            "task_name": "Telemetry",
            "ensure": "present",
            "enabled": False,
        },
        ordinal=2,
        mode="enforce",
    )

    assert result.success is True
    assert result.item["changed"] is True
    assert result.item["status_remediate"] == "ok"
    assert result.item["status_validate"] == "ok"
    assert result.item["evidence"]["remediate"]["result"]["action"] == "disable"


def test_scheduled_task_handler_enforce_absent_removes_task(monkeypatch) -> None:
    sequence = iter(
        [
            _Result(
                exit_code=1,
                stdout='{"task_name":"BadTask","task_path":"\\\\","exists":true,"state":"Ready","enabled":true,"reasons":["task_exists"],"compliant":false}',
            ),
            _Result(exit_code=0, stdout='{"changed":true,"action":"remove"}'),
            _Result(
                exit_code=0,
                stdout='{"task_name":"BadTask","task_path":"\\\\","exists":false,"state":null,"enabled":null,"reasons":[],"compliant":true}',
            ),
        ]
    )
    monkeypatch.setattr(
        "baseliner_agent.resources.windows_resources.run_ps",
        lambda script, timeout_s: next(sequence),
    )

    handler = WindowsScheduledTaskHandler()
    result = handler.run(
        {"id": "task-bad", "task_name": "BadTask", "ensure": "absent"},
        ordinal=3,
        mode="enforce",
    )

    assert result.success is True
    assert result.item["changed"] is True
    assert result.item["evidence"]["remediate"]["result"]["action"] == "remove"


def test_scheduled_task_handler_missing_task_name() -> None:
    handler = WindowsScheduledTaskHandler()
    result = handler.run({"id": "task-x", "ensure": "present"}, ordinal=0, mode="enforce")
    assert result.success is False
    assert result.item["status_detect"] == "fail"
    assert result.item["error"]["type"] == "invalid_resource"


def test_scheduled_task_registered_in_default_handlers() -> None:
    handlers = default_handlers()
    assert "windows.scheduled_task" in handlers
