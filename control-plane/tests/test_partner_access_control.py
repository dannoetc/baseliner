from __future__ import annotations

from datetime import UTC, datetime, timedelta

from baseliner_control_plane.auth import SESSION_COOKIE_NAME, issue_session
from baseliner_control_plane.data import AccessPrincipal, ControlPlaneState
from baseliner_control_plane.main import _principal_context
from starlette.requests import Request


def _provider_principal(cp_state: ControlPlaneState) -> AccessPrincipal:
    return cp_state.resolve_access_principal(
        actor="avery@baseliner.online",
        email="avery@baseliner.online",
        via_admin_key=False,
    )


def test_provider_reporting_denied_without_customer_grant_in_prod(
    cp_state: ControlPlaneState,
) -> None:
    principal = _provider_principal(cp_state)
    allowed = cp_state.authorize_instance_capability("inst-001", "view_reporting", principal)
    assert allowed is False


def test_provider_reporting_allowed_for_dev_instance_override(cp_state: ControlPlaneState) -> None:
    principal = _provider_principal(cp_state)
    # inst-003 is seeded as "staging", normalized to dev.
    allowed = cp_state.authorize_instance_capability("inst-003", "view_reporting", principal)
    assert allowed is True


def test_customer_support_grant_allows_provider_reporting(cp_state: ControlPlaneState) -> None:
    principal = _provider_principal(cp_state)
    now = datetime.now(tz=UTC).replace(microsecond=0)
    grant = cp_state.create_support_grant(
        instance_id="inst-001",
        requested_by="customer-owner@example.com",
        capabilities=["view_reporting"],
        starts_at=now.isoformat().replace("+00:00", "Z"),
        expires_at=(now + timedelta(hours=2)).isoformat().replace("+00:00", "Z"),
        reason="investigate compliance report issue",
        ticket_ref="SUP-123",
    )
    cp_state.approve_support_grant(
        grant_id=str(grant["id"]), approved_by="customer-owner@example.com"
    )

    allowed = cp_state.authorize_instance_capability("inst-001", "view_reporting", principal)
    assert allowed is True


def test_support_grant_listing_is_scoped_by_customer_org(cp_state: ControlPlaneState) -> None:
    now = datetime.now(tz=UTC).replace(microsecond=0)
    cp_state.create_support_grant(
        instance_id="inst-001",
        requested_by="customer-owner@example.com",
        capabilities=["view_reporting"],
        starts_at=now.isoformat().replace("+00:00", "Z"),
        expires_at=(now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        reason="incident triage",
        ticket_ref="SUP-124",
    )
    cp_state.create_support_grant(
        instance_id="inst-002",
        requested_by="other-customer@example.com",
        capabilities=["view_reporting"],
        starts_at=now.isoformat().replace("+00:00", "Z"),
        expires_at=(now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        reason="incident triage",
        ticket_ref="SUP-125",
    )
    customer_principal = AccessPrincipal(
        actor="customer-owner@example.com",
        email="customer-owner@example.com",
        role="customer_admin",
        org_id="org-customer-northwind",
        org_type="customer",
    )
    visible = cp_state.list_support_grants(principal=customer_principal)
    assert visible
    assert all(item["customerOrgId"] == "org-customer-northwind" for item in visible)


def test_principal_context_prefers_session_claims_over_admin_key(cp_app) -> None:
    settings = cp_app.state.settings
    token, _ = issue_session(
        settings,
        claims={
            "actor": "customer-owner@example.com",
            "display_name": "Customer Owner",
            "email": "customer-owner@example.com",
            "role": "customer_admin",
            "org_id": "org-customer-northwind",
            "org_type": "customer",
        },
    )
    cookie_header = f"{SESSION_COOKIE_NAME}={token}"
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/auth/me",
            "headers": [
                (b"x-control-admin-key", settings.control_admin_key.encode("utf-8")),
                (b"cookie", cookie_header.encode("utf-8")),
            ],
            "query_string": b"",
            "scheme": "http",
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
    )
    principal = _principal_context(request, settings, cp_app.state.cp_state)
    assert principal is not None
    assert principal.role == "customer_admin"
    assert principal.org_type == "customer"
