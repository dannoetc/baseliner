from __future__ import annotations

"""Policy upsert validation + upsert semantics.

These tests protect the operator workflow:
  - invalid policy docs are rejected with structured errors
  - upsert-by-name does not create duplicates
"""


def test_policy_upsert_rejects_invalid_document(client):
    # winget.package without package_id should be rejected
    bad = {
        "name": "test-invalid-winget-missing-packageid",
        "description": "should 400",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "winget.package",
                    "id": "firefox",
                    "ensure": "present",
                    # package_id intentionally omitted
                }
            ]
        },
    }

    r = client.post("/api/v1/admin/policies", json=bad)
    assert r.status_code == 400

    j = r.json()
    assert "detail" in j
    detail = j["detail"]
    # We standardize on a nested structure: {message, errors[]}
    assert isinstance(detail, dict)
    assert detail.get("message") in ("policy document invalid", "invalid policy document")

    errs = detail.get("errors")
    assert isinstance(errs, list)
    assert len(errs) >= 1
    assert "path" in errs[0] and "message" in errs[0]


def test_policy_upsert_is_idempotent_by_name(client):
    good = {
        "name": "test-valid-winget-firefox",
        "description": "first",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "winget.package",
                    # allow server normalization to set id from package_id
                    "package_id": "Mozilla.Firefox",
                    "ensure": "present",
                }
            ]
        },
    }

    r1 = client.post("/api/v1/admin/policies", json=good)
    assert r1.status_code == 200
    j1 = r1.json()
    pid1 = j1.get("policy_id")
    assert pid1

    # Same name -> should update existing, not create a new policy
    good["description"] = "second"
    r2 = client.post("/api/v1/admin/policies", json=good)
    assert r2.status_code == 200
    j2 = r2.json()
    pid2 = j2.get("policy_id")
    assert pid2 == pid1


def test_policy_upsert_accepts_windows_resource_types(client):
    payload = {
        "name": "test-valid-windows-resource-types",
        "description": "windows resources",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "windows.registry.value",
                    "id": "reg-disable-guest",
                    "hive": "hklm",
                    "keyPath": r"SOFTWARE\Baseliner",
                    "valueName": "DisableGuest",
                    "valueType": "DWord",
                    "data": 1,
                    "ensure": "present",
                },
                {
                    "type": "windows.registry.key",
                    "id": "reg-key-compliance",
                    "hive": "HKLM",
                    "keyPath": r"SOFTWARE\Baseliner\Compliance",
                    "ensure": "present",
                },
                {
                    "type": "windows.service",
                    "id": "svc-spooler",
                    "serviceName": "Spooler",
                    "startupType": "disabled",
                    "state": "stopped",
                },
                {
                    "type": "windows.feature",
                    "id": "feature-smb1",
                    "featureName": "SMB1Protocol",
                    "ensure": "absent",
                },
                {
                    "type": "windows.local_user",
                    "id": "local-helpdesk",
                    "username": "helpdesk",
                    "groups": ["Administrators", "Remote Desktop Users"],
                },
                {
                    "type": "windows.local_group",
                    "id": "local-group-support",
                    "groupName": "SupportOps",
                    "description": "Support operations",
                    "ensure": "present",
                },
                {
                    "type": "windows.local_group_member",
                    "id": "group-member-helpdesk",
                    "groupName": "Administrators",
                    "memberName": "helpdesk",
                    "ensure": "present",
                },
                {
                    "type": "windows.firewall.rule",
                    "id": "fw-allow-443",
                    "ruleName": "Baseliner Allow 443",
                    "direction": "inbound",
                    "action": "allow",
                    "protocol": "tcp",
                    "local_port": "443",
                    "enabled": True,
                },
                {
                    "type": "windows.defender.preference",
                    "id": "defender-realtime",
                    "settingName": "DisableRealtimeMonitoring",
                    "value": False,
                },
                {
                    "type": "windows.bitlocker.volume",
                    "id": "bitlocker-c",
                    "mountPoint": "C:",
                    "protectionStatus": "on",
                    "minEncryptionPercentage": 95,
                    "ensure": "present",
                },
                {
                    "type": "windows.audit_policy",
                    "id": "audit-logon",
                    "subcategory": "Logon",
                    "setting": "success_and_failure",
                },
                {
                    "type": "windows.firewall.profile",
                    "id": "fw-profile-domain",
                    "profile": "domain",
                    "enabled": True,
                    "ensure": "present",
                },
                {
                    "type": "windows.user_rights_assignment",
                    "id": "rights-deny-rdp",
                    "rightName": "SeDenyRemoteInteractiveLogonRight",
                    "principals": ["Guest", "BUILTIN\\Users"],
                    "ensure": "present",
                },
            ]
        },
    }

    r = client.post("/api/v1/admin/policies", json=payload)
    assert r.status_code == 200

    policy_id = r.json().get("policy_id")
    assert policy_id
    detail = client.get(f"/api/v1/admin/policies/{policy_id}")
    assert detail.status_code == 200
    resources = detail.json()["document"]["resources"]
    assert resources[0]["hive"] == "HKLM"
    assert resources[0]["key_path"] == r"SOFTWARE\Baseliner"
    assert resources[0]["value_name"] == "DisableGuest"
    assert resources[1]["key_path"] == r"SOFTWARE\Baseliner\Compliance"
    assert resources[2]["service_name"] == "Spooler"
    assert resources[3]["feature_name"] == "SMB1Protocol"
    assert resources[5]["group_name"] == "SupportOps"
    assert resources[6]["group_name"] == "Administrators"
    assert resources[6]["member_name"] == "helpdesk"
    assert resources[7]["rule_name"] == "Baseliner Allow 443"
    assert resources[8]["setting_name"] == "DisableRealtimeMonitoring"
    assert resources[9]["mount_point"] == "C:"
    assert resources[9]["protection_status"] == "on"
    assert resources[10]["subcategory"] == "Logon"
    assert resources[10]["setting"] == "success_and_failure"
    assert resources[11]["profile"] == "domain"
    assert resources[12]["right_name"] == "SeDenyRemoteInteractiveLogonRight"


def test_policy_upsert_rejects_invalid_windows_resources(client):
    payload = {
        "name": "test-invalid-windows-resource-types",
        "description": "windows resources invalid",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "windows.registry.value",
                    "id": "reg-bad",
                    "hive": "HKLM",
                    "key_path": r"SOFTWARE\Baseliner",
                    # value_name missing
                },
                {
                    "type": "windows.registry.key",
                    "id": "reg-key-bad",
                    "hive": "",
                    # key_path missing
                },
                {
                    "type": "windows.service",
                    "id": "svc-bad",
                    "service_name": "Spooler",
                    "startup_type": "invalid",
                },
                {
                    "type": "windows.feature",
                    "id": "feature-bad",
                    # feature_name missing
                },
                {
                    "type": "windows.local_user",
                    "id": "user-bad",
                    "groups": "Administrators",
                },
                {
                    "type": "windows.local_group",
                    "id": "group-bad",
                    # missing group name
                },
                {
                    "type": "windows.local_group_member",
                    "id": "group-member-bad",
                    # missing group/member names
                },
                {
                    "type": "windows.firewall.rule",
                    "id": "fw-bad",
                    "rule_name": "",
                    "direction": "sideways",
                },
                {
                    "type": "windows.defender.preference",
                    "id": "defender-bad",
                    # missing setting/value
                },
                {
                    "type": "windows.bitlocker.volume",
                    "id": "bitlocker-bad",
                    # missing mount point
                    "min_encryption_percentage": 110,
                },
                {
                    "type": "windows.audit_policy",
                    "id": "audit-bad",
                    "subcategory": "",
                    "setting": "sometimes",
                },
                {
                    "type": "windows.firewall.profile",
                    "id": "fw-profile-bad",
                    "profile": "office",
                    "enabled": "yes",
                },
                {
                    "type": "windows.user_rights_assignment",
                    "id": "rights-bad",
                    "right_name": "",
                    "principals": "Guest",
                },
            ]
        },
    }

    r = client.post("/api/v1/admin/policies", json=payload)
    assert r.status_code == 400
    errs = r.json()["detail"]["errors"]
    paths = {err["path"] for err in errs}
    assert "document.resources[0].value_name" in paths
    assert "document.resources[1].hive" in paths
    assert "document.resources[1].key_path" in paths
    assert "document.resources[2].startup_type" in paths
    assert "document.resources[3].feature_name" in paths
    assert "document.resources[4].username" in paths
    assert "document.resources[5].group_name" in paths
    assert "document.resources[6].group_name" in paths
    assert "document.resources[6].member_name" in paths
    assert "document.resources[7].rule_name" in paths
    assert "document.resources[7].direction" in paths
    assert "document.resources[8].setting_name" in paths
    assert "document.resources[8].value" in paths
    assert "document.resources[9].mount_point" in paths
    assert "document.resources[9].min_encryption_percentage" in paths
    assert "document.resources[10].subcategory" in paths
    assert "document.resources[10].setting" in paths
    assert "document.resources[11].profile" in paths
    assert "document.resources[11].enabled" in paths
    assert "document.resources[12].right_name" in paths
    assert "document.resources[12].principals" in paths


def test_policy_upsert_normalizes_legacy_registry_dword_alias(client):
    payload = {
        "name": "test-legacy-registry-dword-alias",
        "description": "legacy alias normalization",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "registry.dword",
                    "id": "legacy-reg-1",
                    "path": r"HKLM\SOFTWARE\Baseliner\Telemetry",
                    "name": "AllowTelemetry",
                    "value": 0,
                    "ensure": "present",
                }
            ]
        },
    }

    r = client.post("/api/v1/admin/policies", json=payload)
    assert r.status_code == 200

    policy_id = r.json().get("policy_id")
    assert policy_id
    detail = client.get(f"/api/v1/admin/policies/{policy_id}")
    assert detail.status_code == 200
    resources = detail.json()["document"]["resources"]
    assert len(resources) == 1
    item = resources[0]
    assert item["type"] == "windows.registry.value"
    assert item["hive"] == "HKLM"
    assert item["key_path"] == r"SOFTWARE\Baseliner\Telemetry"
    assert item["value_name"] == "AllowTelemetry"
    assert item["value_type"] == "DWord"
    assert item["data"] == 0


def test_policy_upsert_accepts_baseliner_agent_settings_resource(client):
    payload = {
        "name": "test-agent-settings-resource-valid",
        "description": "agent settings policy resource",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "baseliner.agent.settings",
                    "id": "agent-settings-default",
                    "settings": {
                        "poll_interval_seconds": 120,
                        "heartbeat_interval_seconds": 30,
                        "command_poll_interval_seconds": 5,
                        "drift_sweep_interval_seconds": 86400,
                        "allow_run_library_script_commands": True,
                        "queue_warn_depth": 250,
                    },
                }
            ]
        },
    }
    r = client.post("/api/v1/admin/policies", json=payload)
    assert r.status_code == 200, r.text


def test_policy_upsert_rejects_invalid_baseliner_agent_settings_resource(client):
    payload = {
        "name": "test-agent-settings-resource-invalid",
        "description": "agent settings policy resource invalid",
        "schema_version": "1.0",
        "is_active": True,
        "document": {
            "resources": [
                {
                    "type": "baseliner.agent.settings",
                    "id": "agent-settings-default",
                    "settings": {
                        "poll_interval_seconds": -5,
                        "drift_sweep_interval_seconds": 60,
                        "allow_run_library_script_commands": "yes",
                        "unknown_key": 1,
                    },
                }
            ]
        },
    }
    r = client.post("/api/v1/admin/policies", json=payload)
    assert r.status_code == 400, r.text
    errs = r.json()["detail"]["errors"]
    paths = {err["path"] for err in errs}
    assert "document.resources[0].settings.poll_interval_seconds" in paths
    assert "document.resources[0].settings.drift_sweep_interval_seconds" in paths
    assert "document.resources[0].settings.allow_run_library_script_commands" in paths
    assert "document.resources[0].settings.unknown_key" in paths
