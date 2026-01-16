from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx


class OIDCDiscoveryError(Exception):
    pass


@dataclass(frozen=True)
class OIDCDiscoveryMetadata:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    supported_scopes: list[str] | None = None


class OIDCDiscoveryCache:
    def __init__(self, ttl_seconds: int = 300):
        self.ttl_seconds = ttl_seconds
        self._cache: dict[str, tuple[float, OIDCDiscoveryMetadata]] = {}

    def get(self, issuer_url: str) -> OIDCDiscoveryMetadata | None:
        cached = self._cache.get(issuer_url)
        if not cached:
            return None
        ts, data = cached
        if time.monotonic() - ts > self.ttl_seconds:
            self._cache.pop(issuer_url, None)
            return None
        return data

    def set(self, issuer_url: str, metadata: OIDCDiscoveryMetadata) -> None:
        self._cache[issuer_url] = (time.monotonic(), metadata)


_DISCOVERY_CACHE = OIDCDiscoveryCache()


def _normalize_scopes(raw: Any) -> list[str] | None:
    if isinstance(raw, list):
        return [str(x) for x in raw if isinstance(x, (str, int, float))]
    return None


def discover_oidc(issuer_url: str) -> OIDCDiscoveryMetadata:
    issuer = issuer_url.rstrip("/")
    cached = _DISCOVERY_CACHE.get(issuer)
    if cached:
        return cached

    url = issuer + "/.well-known/openid-configuration"
    try:
        resp = httpx.get(url, timeout=5.0)
        resp.raise_for_status()
        payload = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise OIDCDiscoveryError(f"OIDC discovery failed: {exc}") from exc

    if not isinstance(payload, dict):
        raise OIDCDiscoveryError("OIDC discovery returned invalid payload")

    authorization_endpoint = payload.get("authorization_endpoint")
    token_endpoint = payload.get("token_endpoint")
    jwks_uri = payload.get("jwks_uri")
    issuer_value = payload.get("issuer") or issuer

    if not authorization_endpoint or not token_endpoint or not jwks_uri:
        raise OIDCDiscoveryError("OIDC discovery missing required endpoints")

    metadata = OIDCDiscoveryMetadata(
        issuer=str(issuer_value),
        authorization_endpoint=str(authorization_endpoint),
        token_endpoint=str(token_endpoint),
        jwks_uri=str(jwks_uri),
        supported_scopes=_normalize_scopes(payload.get("scopes_supported")),
    )
    _DISCOVERY_CACHE.set(issuer, metadata)
    return metadata
