from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class M365ClientCredentials:
    tenant_id: str
    client_id: str
    client_secret: str


class MicrosoftGraphClient:
    def __init__(
        self,
        *,
        creds: M365ClientCredentials,
        timeout_seconds: int = 20,
    ) -> None:
        self._creds = creds
        self._timeout = max(5, int(timeout_seconds))
        self._base = "https://graph.microsoft.com/v1.0"

    def _access_token(self, *, scope: str = "https://graph.microsoft.com/.default") -> str:
        token_url = (
            f"https://login.microsoftonline.com/{self._creds.tenant_id}/oauth2/v2.0/token"
        )
        payload = {
            "client_id": self._creds.client_id,
            "client_secret": self._creds.client_secret,
            "scope": scope,
            "grant_type": "client_credentials",
        }
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(token_url, data=payload)
            resp.raise_for_status()
            data = resp.json()
        token = str(data.get("access_token") or "").strip()
        if not token:
            raise RuntimeError("m365 token response missing access_token")
        return token

    def _get_paginated(self, path: str, *, top: int = 200) -> list[dict[str, Any]]:
        token = self._access_token()
        url = f"{self._base}/{path.lstrip('/')}"
        params = {"$top": str(max(1, min(int(top), 999)))}
        items: list[dict[str, Any]] = []
        with httpx.Client(timeout=self._timeout) as client:
            next_url: str | None = url
            while next_url:
                if next_url == url:
                    resp = client.get(
                        next_url,
                        params=params,
                        headers={"Authorization": f"Bearer {token}"},
                    )
                else:
                    resp = client.get(next_url, headers={"Authorization": f"Bearer {token}"})
                resp.raise_for_status()
                payload = resp.json()
                values = payload.get("value")
                if isinstance(values, list):
                    for row in values:
                        if isinstance(row, dict):
                            items.append(row)
                nxt = payload.get("@odata.nextLink")
                next_url = str(nxt).strip() if nxt else None
        return items

    def test_connection(self) -> dict[str, Any]:
        token = self._access_token()
        with httpx.Client(timeout=self._timeout) as client:
            org_resp = client.get(
                f"{self._base}/organization",
                headers={"Authorization": f"Bearer {token}"},
            )
            org_resp.raise_for_status()
            org_data = org_resp.json()
        count = 0
        if isinstance(org_data, dict) and isinstance(org_data.get("value"), list):
            count = len(org_data["value"])
        return {
            "ok": True,
            "organization_count": count,
        }

    def fetch_inventory(self, *, page_limit: int = 200) -> dict[str, list[dict[str, Any]]]:
        users = self._get_paginated("users?$select=id,displayName,userPrincipalName,accountEnabled", top=page_limit)
        groups = self._get_paginated("groups?$select=id,displayName,mailEnabled,securityEnabled", top=page_limit)
        devices = self._get_paginated("devices?$select=id,displayName,deviceId,accountEnabled,approximateLastSignInDateTime", top=page_limit)
        managed_devices = self._get_paginated(
            "deviceManagement/managedDevices?$select=id,azureADDeviceId,deviceName,operatingSystem,osVersion,ownerType,managementState,complianceState,lastSyncDateTime",
            top=page_limit,
        )
        device_configurations = self._get_paginated(
            "deviceManagement/deviceConfigurations?$select=id,displayName,lastModifiedDateTime", top=page_limit
        )
        compliance_policies = self._get_paginated(
            "deviceManagement/deviceCompliancePolicies?$select=id,displayName,lastModifiedDateTime", top=page_limit
        )
        return {
            "entra_users": users,
            "entra_groups": groups,
            "entra_devices": devices,
            "intune_managed_devices": managed_devices,
            "intune_device_configurations": device_configurations,
            "intune_device_compliance_policies": compliance_policies,
        }
