from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

import httpx
from fastapi import HTTPException, status

ALLOWED_ALGS = {"RS256"}
_SHA256_DIGESTINFO_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def _b64url_decode(val: str) -> bytes:
    padding = "=" * ((4 - len(val) % 4) % 4)
    return base64.urlsafe_b64decode(val + padding)


def _verify_rs256(signing_input: bytes, signature: bytes, key_dict: dict[str, Any]) -> None:
    try:
        n_b = _b64url_decode(key_dict["n"])
        e_b = _b64url_decode(key_dict["e"])
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid JWKS key"
        ) from e

    n_int = int.from_bytes(n_b, "big")
    e_int = int.from_bytes(e_b, "big")

    k = (n_int.bit_length() + 7) // 8
    sig_int = int.from_bytes(signature, "big")
    em_int = pow(sig_int, e_int, n_int)
    em = em_int.to_bytes(k, "big")

    digest = hashlib.sha256(signing_input).digest()
    t = _SHA256_DIGESTINFO_PREFIX + digest

    if len(em) < len(t) + 11:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    if not (em[0] == 0x00 and em[1] == 0x01):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    try:
        sep_idx = em.index(b"\x00", 2)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature"
        ) from e

    if any(x != 0xFF for x in em[2:sep_idx]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    if em[sep_idx + 1 :] != t:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")


class JWKSCache:
    def __init__(self, ttl_seconds: int = 300):
        self.ttl_seconds = ttl_seconds
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def get(self, url: str, fetcher: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
        now = time.monotonic()
        cached = self._cache.get(url)
        if cached:
            ts, data = cached
            if now - ts < self.ttl_seconds:
                return data

        data = fetcher(url)
        self._cache[url] = (now, data)
        return data

    def clear(self) -> None:
        self._cache.clear()


def _http_fetcher(url: str) -> dict[str, Any]:
    resp = httpx.get(url, timeout=5.0)
    resp.raise_for_status()
    payload = resp.json()
    if not isinstance(payload, dict):
        raise ValueError("Invalid JWKS payload")
    return payload


@dataclass
class OIDCConfig:
    issuer: str
    audience: str
    jwks_url: str
    enabled: bool


class OIDCValidator:
    def __init__(self, cfg: OIDCConfig, *, cache: JWKSCache | None = None):
        self.cfg = cfg
        self.cache = cache or JWKSCache()

    def _get_jwks(self) -> dict[str, Any]:
        if not self.cfg.jwks_url:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="JWKS URL unset"
            )

        try:
            return self.cache.get(self.cfg.jwks_url, _http_fetcher)
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="JWKS fetch failed"
            ) from e
        except Exception as e:  # pragma: no cover - defensive guard
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="JWKS fetch failed"
            ) from e

    def _select_key(self, jwks: dict[str, Any], kid: str) -> dict[str, Any]:
        keys = jwks.get("keys", []) if isinstance(jwks, dict) else []
        for key in keys:
            if key.get("kid") == kid:
                return key
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No matching JWKS key",
        )

    def _verify_claims(self, payload: dict[str, Any]) -> None:
        if payload.get("iss") != self.cfg.issuer:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid issuer")

        aud = payload.get("aud")
        if self.cfg.audience:
            if isinstance(aud, list):
                if self.cfg.audience not in aud:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid audience"
                    )
            elif aud != self.cfg.audience:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid audience"
                )

        now = datetime.now(timezone.utc).timestamp()
        exp = payload.get("exp")
        if exp is not None and float(exp) < now:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")

        nbf = payload.get("nbf")
        if nbf is not None and float(nbf) > now:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Token not yet valid"
            )

    def validate(self, token: str) -> dict[str, Any]:
        if not self.cfg.enabled:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="OIDC disabled")

        try:
            header_b64, payload_b64, signature_b64 = token.split(".")
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token"
            ) from e

        try:
            header = json.loads(_b64url_decode(header_b64))
            payload = json.loads(_b64url_decode(payload_b64))
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
            ) from e

        kid = header.get("kid")
        if not kid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token kid"
            )

        alg = header.get("alg")
        if alg not in ALLOWED_ALGS:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Unsupported signing alg"
            )

        jwks = self._get_jwks()
        key_dict = self._select_key(jwks, kid)

        signing_input = f"{header_b64}.{payload_b64}".encode()
        signature = _b64url_decode(signature_b64)
        _verify_rs256(signing_input, signature, key_dict)

        self._verify_claims(payload)
        return payload
