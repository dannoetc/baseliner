from __future__ import annotations

import base64
import json
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


def canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _strip_signature(bundle: dict[str, Any]) -> dict[str, Any]:
    if "signature" not in bundle:
        return dict(bundle)
    cleaned = dict(bundle)
    cleaned.pop("signature", None)
    return cleaned


def sign_bundle(bundle: dict[str, Any], private_key: Ed25519PrivateKey) -> str:
    payload = _strip_signature(bundle)
    payload_bytes = canonical_json_bytes(payload)
    signature = private_key.sign(payload_bytes)
    return base64.b64encode(signature).decode("utf-8")


def verify_bundle(bundle: dict[str, Any], public_key: Ed25519PublicKey) -> None:
    signature_block = bundle.get("signature")
    if not isinstance(signature_block, dict):
        raise ValueError("bundle signature missing")
    alg = str(signature_block.get("alg") or "").lower()
    if alg != "ed25519":
        raise ValueError("unsupported signature algorithm")
    sig_b64 = signature_block.get("sig")
    if not isinstance(sig_b64, str) or not sig_b64.strip():
        raise ValueError("signature payload missing")
    try:
        sig_bytes = base64.b64decode(sig_b64)
    except Exception as exc:
        raise ValueError("invalid signature encoding") from exc

    payload_bytes = canonical_json_bytes(_strip_signature(bundle))
    try:
        public_key.verify(sig_bytes, payload_bytes)
    except Exception as exc:
        raise ValueError("signature verification failed") from exc


def load_ed25519_private_key(value: str) -> Ed25519PrivateKey:
    raw = value.strip()
    if raw.startswith("-----BEGIN"):
        return serialization.load_pem_private_key(raw.encode("utf-8"), password=None)
    key_bytes = base64.b64decode(raw)
    return Ed25519PrivateKey.from_private_bytes(key_bytes)


def load_ed25519_public_key(value: str) -> Ed25519PublicKey:
    raw = value.strip()
    if raw.startswith("-----BEGIN"):
        return serialization.load_pem_public_key(raw.encode("utf-8"))
    key_bytes = base64.b64decode(raw)
    return Ed25519PublicKey.from_public_bytes(key_bytes)
