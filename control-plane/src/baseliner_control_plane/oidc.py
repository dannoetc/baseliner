from __future__ import annotations

from functools import lru_cache
from urllib.parse import urlencode

import httpx

from .config import Settings


class OIDCError(RuntimeError):
    pass


@lru_cache(maxsize=8)
def _discover(discovery_url: str, timeout_seconds: int) -> dict[str, object]:
    with httpx.Client(timeout=timeout_seconds) as client:
        response = client.get(discovery_url)
    if response.status_code != 200:
        raise OIDCError(f"oidc discovery failed ({response.status_code})")
    payload = response.json()
    if not isinstance(payload, dict):
        raise OIDCError("oidc discovery returned invalid payload")
    return payload


def _discovered_config(settings: Settings) -> dict[str, object]:
    return _discover(settings.control_oidc_discovery_url, settings.control_oidc_timeout_seconds)


def build_authorization_url(
    settings: Settings, *, state: str, nonce: str, code_challenge: str
) -> str:
    config = _discovered_config(settings)
    auth_endpoint = config.get("authorization_endpoint")
    if not isinstance(auth_endpoint, str) or not auth_endpoint:
        raise OIDCError("oidc authorization endpoint missing")
    query = urlencode(
        {
            "client_id": settings.control_oidc_client_id,
            "response_type": "code",
            "scope": " ".join(settings.control_oidc_scopes),
            "redirect_uri": settings.control_oidc_redirect_uri,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{auth_endpoint}?{query}"


def exchange_code_for_tokens(
    settings: Settings, *, code: str, code_verifier: str
) -> dict[str, object]:
    config = _discovered_config(settings)
    token_endpoint = config.get("token_endpoint")
    if not isinstance(token_endpoint, str) or not token_endpoint:
        raise OIDCError("oidc token endpoint missing")

    payload: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": settings.control_oidc_redirect_uri,
        "client_id": settings.control_oidc_client_id,
        "code_verifier": code_verifier,
    }
    if settings.control_oidc_client_secret:
        payload["client_secret"] = settings.control_oidc_client_secret

    with httpx.Client(timeout=settings.control_oidc_timeout_seconds) as client:
        response = client.post(token_endpoint, data=payload)
    if response.status_code != 200:
        raise OIDCError(f"oidc token exchange failed ({response.status_code})")
    token_payload = response.json()
    if not isinstance(token_payload, dict):
        raise OIDCError("oidc token exchange returned invalid payload")
    return token_payload


def fetch_userinfo(settings: Settings, *, access_token: str) -> dict[str, object]:
    config = _discovered_config(settings)
    userinfo_endpoint = config.get("userinfo_endpoint")
    if not isinstance(userinfo_endpoint, str) or not userinfo_endpoint:
        raise OIDCError("oidc userinfo endpoint missing")
    with httpx.Client(timeout=settings.control_oidc_timeout_seconds) as client:
        response = client.get(
            userinfo_endpoint, headers={"Authorization": f"Bearer {access_token}"}
        )
    if response.status_code != 200:
        raise OIDCError(f"oidc userinfo request failed ({response.status_code})")
    userinfo = response.json()
    if not isinstance(userinfo, dict):
        raise OIDCError("oidc userinfo returned invalid payload")
    if not isinstance(userinfo.get("sub"), str) or not userinfo.get("sub"):
        raise OIDCError("oidc userinfo missing subject")
    return userinfo
