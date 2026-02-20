from __future__ import annotations

from baseliner_control_plane.auth import (
    issue_oidc_state,
    sanitize_next_path,
    verify_oidc_state,
)


def test_sanitize_next_path_enforces_relative_paths() -> None:
    assert sanitize_next_path("/dashboard") == "/dashboard"
    assert sanitize_next_path("https://evil.example") == "/dashboard"
    assert sanitize_next_path("//evil.example") == "/dashboard"
    assert sanitize_next_path(None) == "/dashboard"


def test_oidc_state_round_trip(cp_app) -> None:
    token, _, _ = issue_oidc_state(
        cp_app.state.settings,
        next_path="/instances",
        code_verifier="verifier-123",
        nonce="nonce-123",
    )
    payload = verify_oidc_state(token, cp_app.state.settings)
    assert payload is not None
    assert payload["next"] == "/instances"
    assert payload["verifier"] == "verifier-123"
    assert payload["nonce"] == "nonce-123"


def test_oidc_state_rejects_tampered_token(cp_app) -> None:
    token, _, _ = issue_oidc_state(
        cp_app.state.settings,
        next_path="/dashboard",
        code_verifier="verifier-123",
        nonce="nonce-123",
    )
    tampered = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert verify_oidc_state(tampered, cp_app.state.settings) is None
