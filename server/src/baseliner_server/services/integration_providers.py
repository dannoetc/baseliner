from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class TicketCreateResult:
    provider: str
    ticket_id: str
    ticket_url: str | None
    status: str
    raw: dict[str, Any]


def _extract_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("items", "data", "results", "value"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def _normalize_status(raw: Any) -> str:
    value = str(raw or "").strip().lower()
    if not value:
        return "unknown"
    return value


def _normalize_severity(raw: Any) -> str:
    value = str(raw or "").strip().lower()
    if value in {"critical", "high", "medium", "low", "info", "informational"}:
        if value == "informational":
            return "info"
        return value
    if value in {"sev1", "p1"}:
        return "critical"
    if value in {"sev2", "p2"}:
        return "high"
    if value in {"sev3", "p3"}:
        return "medium"
    if value in {"sev4", "p4"}:
        return "low"
    return "medium"


def _resolve_external_id(item: dict[str, Any]) -> str:
    for key in ("id", "external_id", "asset_id", "host_id", "device_id", "hostname", "name"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _resolve_title(item: dict[str, Any], *, fallback: str) -> str:
    for key in ("title", "name", "summary", "description", "cve"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return fallback


def _resolve_control_id(item: dict[str, Any], *, provider: str) -> str:
    for key in ("control_id", "controlId", "control"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    cve = item.get("cve")
    if isinstance(cve, str) and cve.strip():
        return cve.strip().upper()
    return f"{provider.upper()}-FINDING"


def _auth_headers(config: dict[str, Any], secrets: dict[str, str]) -> dict[str, str]:
    headers: dict[str, str] = {"Accept": "application/json"}
    token = (secrets.get("api_key") or secrets.get("api_token") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
        return headers
    username = str(config.get("username") or "").strip()
    password = (secrets.get("password") or "").strip()
    if username and password:
        import base64

        raw = f"{username}:{password}".encode("utf-8")
        headers["Authorization"] = f"Basic {base64.b64encode(raw).decode('utf-8')}"
    return headers


def _request_json(
    *,
    method: str,
    base_url: str,
    path: str,
    config: dict[str, Any],
    secrets: dict[str, str],
    timeout_seconds: int = 20,
    body: dict[str, Any] | None = None,
) -> Any:
    url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
    headers = _auth_headers(config, secrets)
    if body is not None:
        headers["Content-Type"] = "application/json"
    verify_tls_raw = str(config.get("tls_verify", "true")).strip().lower()
    verify_tls = verify_tls_raw not in {"0", "false", "no", "off"}
    with httpx.Client(timeout=max(5, int(timeout_seconds)), verify=verify_tls) as client:
        response = client.request(method.upper(), url, headers=headers, json=body)
        response.raise_for_status()
        if not response.content:
            return {}
        return response.json()


def _synthetic_external_inventory(provider: str) -> dict[str, list[dict[str, Any]]]:
    provider_label = provider.upper()
    return {
        "external_assets": [
            {
                "asset_type": "endpoint",
                "external_id": f"{provider}-stub-asset-1",
                "display_name": f"{provider_label}-STUB-ASSET-01",
                "status": "active",
                "raw": {"provider": provider, "stub": True},
            }
        ],
        "external_findings": [
            {
                "finding_key": f"{provider}:stub-finding-1",
                "control_id": f"{provider_label}-STUB-CONTROL",
                "title": f"{provider_label} stub finding",
                "severity": "medium",
                "status": "open",
                "asset_external_id": f"{provider}-stub-asset-1",
                "evidence": {"provider": provider, "stub": True},
            }
        ],
    }


def fetch_external_inventory(
    *,
    provider: str,
    config: dict[str, Any],
    secrets: dict[str, str],
    stub_mode: bool,
    timeout_seconds: int = 20,
) -> dict[str, list[dict[str, Any]]]:
    provider_name = provider.strip().lower()
    if stub_mode:
        return _synthetic_external_inventory(provider_name)

    base_url = str(config.get("base_url") or config.get("api_base_url") or "").strip()
    if not base_url:
        raise RuntimeError(f"{provider_name} connection missing base_url")

    assets_path = str(config.get("assets_path") or "/api/v1/assets").strip() or "/api/v1/assets"
    findings_path = (
        str(config.get("findings_path") or "/api/v1/findings").strip() or "/api/v1/findings"
    )

    assets_payload = _request_json(
        method="GET",
        base_url=base_url,
        path=assets_path,
        config=config,
        secrets=secrets,
        timeout_seconds=timeout_seconds,
    )
    findings_payload = _request_json(
        method="GET",
        base_url=base_url,
        path=findings_path,
        config=config,
        secrets=secrets,
        timeout_seconds=timeout_seconds,
    )

    assets: list[dict[str, Any]] = []
    for item in _extract_items(assets_payload):
        external_id = _resolve_external_id(item)
        if not external_id:
            continue
        display_name = _resolve_title(item, fallback=external_id)
        status = _normalize_status(item.get("status") or item.get("state") or "active")
        assets.append(
            {
                "asset_type": str(item.get("asset_type") or item.get("type") or "endpoint"),
                "external_id": external_id,
                "display_name": display_name,
                "status": status,
                "raw": item,
            }
        )

    findings: list[dict[str, Any]] = []
    for item in _extract_items(findings_payload):
        finding_key = str(
            item.get("finding_key")
            or item.get("id")
            or item.get("vuln_id")
            or item.get("qid")
            or ""
        ).strip()
        if not finding_key:
            asset_id = _resolve_external_id(item)
            finding_key = (
                f"{provider_name}:{asset_id or 'unknown'}:"
                f"{str(item.get('cve') or item.get('title') or 'finding').strip()}"
            )
        asset_external_id = str(
            item.get("asset_external_id")
            or item.get("asset_id")
            or item.get("host_id")
            or item.get("device_id")
            or ""
        ).strip()
        findings.append(
            {
                "finding_key": finding_key,
                "control_id": _resolve_control_id(item, provider=provider_name),
                "title": _resolve_title(item, fallback="External finding"),
                "severity": _normalize_severity(item.get("severity")),
                "status": _normalize_status(item.get("status") or item.get("state") or "open"),
                "asset_external_id": asset_external_id or None,
                "evidence": item,
            }
        )

    return {"external_assets": assets, "external_findings": findings}


def test_external_connection(
    *,
    provider: str,
    config: dict[str, Any],
    secrets: dict[str, str],
    stub_mode: bool,
    timeout_seconds: int = 20,
) -> tuple[bool, str]:
    provider_name = provider.strip().lower()
    if provider_name == "microsoft365":
        return True, "Delegated to Microsoft Graph validation flow."
    if stub_mode:
        return True, "Connection structurally valid (stub mode enabled)."
    base_url = str(config.get("base_url") or config.get("api_base_url") or "").strip()
    if not base_url:
        return False, "Connection requires base_url."
    health_path = str(config.get("health_path") or "/health").strip() or "/health"
    try:
        _request_json(
            method="GET",
            base_url=base_url,
            path=health_path,
            config=config,
            secrets=secrets,
            timeout_seconds=timeout_seconds,
        )
    except Exception as exc:
        return False, f"Connection test failed: {exc}"
    return True, "Connection test succeeded."


def create_provider_ticket(
    *,
    provider: str,
    config: dict[str, Any],
    secrets: dict[str, str],
    title: str,
    description: str,
    severity: str,
    finding_key: str,
    timeout_seconds: int = 20,
) -> TicketCreateResult:
    provider_name = provider.strip().lower()
    if provider_name != "halopsa":
        raise RuntimeError(f"ticketing not supported for provider '{provider_name}'")

    base_url = str(config.get("base_url") or config.get("api_base_url") or "").strip()
    if not base_url:
        raise RuntimeError("halopsa connection missing base_url")
    ticket_path = str(config.get("ticket_path") or "/api/v1/tickets").strip()
    if not ticket_path:
        ticket_path = "/api/v1/tickets"

    payload = {
        "summary": title,
        "description": description,
        "priority": severity.lower(),
        "external_reference": finding_key,
        "source": "baseliner",
    }
    response = _request_json(
        method="POST",
        base_url=base_url,
        path=ticket_path,
        config=config,
        secrets=secrets,
        timeout_seconds=timeout_seconds,
        body=payload,
    )
    if not isinstance(response, dict):
        raise RuntimeError("halopsa ticket API returned non-object payload")
    ticket_id = str(
        response.get("ticket_id")
        or response.get("id")
        or response.get("ticketId")
        or ""
    ).strip()
    if not ticket_id:
        raise RuntimeError("halopsa ticket API response missing ticket id")
    ticket_url_value = response.get("ticket_url") or response.get("url")
    ticket_url = str(ticket_url_value).strip() if isinstance(ticket_url_value, str) else None
    return TicketCreateResult(
        provider=provider_name,
        ticket_id=ticket_id,
        ticket_url=ticket_url,
        status=str(response.get("status") or "created"),
        raw=response,
    )


def push_compliance_scorecard_remediation_status(
    *,
    config: dict[str, Any],
    secrets: dict[str, str],
    finding_key: str,
    payload: dict[str, Any],
    timeout_seconds: int = 20,
) -> dict[str, Any]:
    base_url = str(config.get("base_url") or config.get("api_base_url") or "").strip()
    if not base_url:
        raise RuntimeError("compliancescorecard connection missing base_url")
    path = (
        str(config.get("remediation_events_path") or "/api/v1/remediations/events").strip()
        or "/api/v1/remediations/events"
    )
    body = {"finding_key": finding_key, **payload}
    response = _request_json(
        method="POST",
        base_url=base_url,
        path=path,
        config=config,
        secrets=secrets,
        timeout_seconds=timeout_seconds,
        body=body,
    )
    if isinstance(response, dict):
        return response
    return {"ok": True}

