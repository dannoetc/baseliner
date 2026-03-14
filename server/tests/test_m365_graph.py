from __future__ import annotations

from baseliner_server.services.m365_graph import M365ClientCredentials, MicrosoftGraphClient


def test_fetch_inventory_derives_windows_update_rings_from_device_configurations(
    monkeypatch,
) -> None:
    client = MicrosoftGraphClient(
        creds=M365ClientCredentials(
            tenant_id="tenant-id",
            client_id="client-id",
            client_secret="client-secret",
        )
    )

    calls: list[str] = []

    def fake_get_paginated(path: str, *, top: int) -> list[dict[str, object]]:
        calls.append(path)
        if path == "users?$select=id,displayName,userPrincipalName,accountEnabled":
            return []
        if path == "groups?$select=id,displayName,mailEnabled,securityEnabled":
            return []
        if (
            path
            == "devices?$select=id,displayName,deviceId,accountEnabled,approximateLastSignInDateTime"
        ):
            return []
        if (
            path
            == "deviceManagement/managedDevices?$select=id,azureADDeviceId,deviceName,operatingSystem,osVersion,ownerType,managementState,complianceState,lastSyncDateTime"
        ):
            return []
        if (
            path
            == "deviceManagement/deviceConfigurations?$select=id,displayName,lastModifiedDateTime"
        ):
            return [
                {
                    "id": "ring-1",
                    "displayName": "Windows Ring 1",
                    "@odata.type": "#microsoft.graph.windowsUpdateForBusinessConfiguration",
                },
                {
                    "id": "config-1",
                    "displayName": "Generic Config",
                    "@odata.type": "#microsoft.graph.deviceConfiguration",
                },
            ]
        if (
            path
            == "deviceManagement/deviceCompliancePolicies?$select=id,displayName,lastModifiedDateTime"
        ):
            return []
        raise AssertionError(f"unexpected path: {path}")

    monkeypatch.setattr(client, "_get_paginated", fake_get_paginated)

    inventory = client.fetch_inventory(page_limit=200)

    assert inventory["intune_windows_update_rings"] == [
        {
            "id": "ring-1",
            "displayName": "Windows Ring 1",
            "@odata.type": "#microsoft.graph.windowsUpdateForBusinessConfiguration",
        }
    ]
    assert not any(
        "windowsUpdateForBusinessConfiguration" in path
        and "deviceConfigurations?$select" not in path
        for path in calls
    )
