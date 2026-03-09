from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
from httpx import HTTPStatusError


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
        self._retryable_statuses = {429, 500, 502, 503, 504}

    def _retry_schedule_seconds(self) -> list[int]:
        return [5, 10, 20]

    def _sleep_seconds(self, response: httpx.Response | None, *, attempt: int) -> float:
        if response is not None:
            retry_after = response.headers.get("Retry-After")
            if retry_after:
                try:
                    parsed = float(retry_after)
                    if parsed > 0:
                        return parsed
                except ValueError:
                    pass
        schedule = self._retry_schedule_seconds()
        if not schedule:
            return 0
        idx = min(max(0, attempt - 1), len(schedule) - 1)
        return float(schedule[idx])

    def _request_with_retry(
        self,
        client: httpx.Client,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        params: dict[str, str] | None = None,
        data: dict[str, str] | None = None,
    ) -> httpx.Response:
        attempts = max(1, len(self._retry_schedule_seconds()) + 1)
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            response: httpx.Response | None = None
            try:
                response = client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    params=params,
                    data=data,
                )
                if response.status_code not in self._retryable_statuses:
                    response.raise_for_status()
                    return response
                if attempt >= attempts:
                    response.raise_for_status()
            except HTTPStatusError as exc:
                last_error = exc
                response = exc.response
                if response.status_code not in self._retryable_statuses or attempt >= attempts:
                    raise
            except Exception as exc:  # pragma: no cover - network failure path
                last_error = exc
                if attempt >= attempts:
                    raise

            sleep_seconds = self._sleep_seconds(response, attempt=attempt)
            if sleep_seconds > 0:
                import time

                time.sleep(sleep_seconds)
        if last_error is not None:
            raise last_error
        raise RuntimeError("request retry loop exhausted")

    def _access_token(self, *, scope: str = "https://graph.microsoft.com/.default") -> str:
        token_url = f"https://login.microsoftonline.com/{self._creds.tenant_id}/oauth2/v2.0/token"
        payload = {
            "client_id": self._creds.client_id,
            "client_secret": self._creds.client_secret,
            "scope": scope,
            "grant_type": "client_credentials",
        }
        with httpx.Client(timeout=self._timeout) as client:
            resp = self._request_with_retry(
                client,
                "POST",
                token_url,
                headers={},
                data=payload,
            )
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
                    resp = self._request_with_retry(
                        client,
                        "GET",
                        next_url,
                        params=params,
                        headers={"Authorization": f"Bearer {token}"},
                    )
                else:
                    resp = self._request_with_retry(
                        client,
                        "GET",
                        next_url,
                        headers={"Authorization": f"Bearer {token}"},
                    )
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
            org_resp = self._request_with_retry(
                client,
                "GET",
                f"{self._base}/organization",
                headers={"Authorization": f"Bearer {token}"},
            )
            org_data = org_resp.json()
        count = 0
        if isinstance(org_data, dict) and isinstance(org_data.get("value"), list):
            count = len(org_data["value"])
        return {
            "ok": True,
            "organization_count": count,
        }

    def fetch_inventory(self, *, page_limit: int = 200) -> dict[str, list[dict[str, Any]]]:
        users = self._get_paginated(
            "users?$select=id,displayName,userPrincipalName,accountEnabled", top=page_limit
        )
        groups = self._get_paginated(
            "groups?$select=id,displayName,mailEnabled,securityEnabled", top=page_limit
        )
        devices = self._get_paginated(
            "devices?$select=id,displayName,deviceId,accountEnabled,approximateLastSignInDateTime",
            top=page_limit,
        )
        managed_devices = self._get_paginated(
            "deviceManagement/managedDevices?$select=id,azureADDeviceId,deviceName,operatingSystem,osVersion,ownerType,managementState,complianceState,lastSyncDateTime",
            top=page_limit,
        )
        device_configurations = self._get_paginated(
            "deviceManagement/deviceConfigurations?$select=id,displayName,lastModifiedDateTime",
            top=page_limit,
        )
        windows_update_rings = self._get_paginated(
            (
                "deviceManagement/deviceConfigurations/"
                "microsoft.graph.windowsUpdateForBusinessConfiguration"
                "?$select=id,displayName,lastModifiedDateTime,"
                "qualityUpdatesDeferralPeriodInDays,featureUpdatesDeferralPeriodInDays,"
                "automaticUpdateMode,deliveryOptimizationMode"
            ),
            top=page_limit,
        )
        compliance_policies = self._get_paginated(
            "deviceManagement/deviceCompliancePolicies?$select=id,displayName,lastModifiedDateTime",
            top=page_limit,
        )
        group_memberships: list[dict[str, Any]] = []
        for group in groups:
            if not isinstance(group, dict):
                continue
            group_id = str(group.get("id") or "").strip()
            if not group_id:
                continue
            members = self._get_paginated(
                f"groups/{group_id}/transitiveMembers/microsoft.graph.device?$select=id,deviceId,displayName",
                top=page_limit,
            )
            group_memberships.append(
                {
                    "group_id": group_id,
                    "group_display_name": group.get("displayName"),
                    "members": members,
                }
            )
        return {
            "entra_users": users,
            "entra_groups": groups,
            "entra_group_memberships": group_memberships,
            "entra_devices": devices,
            "intune_managed_devices": managed_devices,
            "intune_device_configurations": device_configurations,
            "intune_windows_update_rings": windows_update_rings,
            "intune_device_compliance_policies": compliance_policies,
        }
