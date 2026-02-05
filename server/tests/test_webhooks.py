from __future__ import annotations

import uuid

import httpx
import pytest
from baseliner_server.db.models import WebhookEndpoint
from baseliner_server.services.webhooks import (
    classify_delivery_decision,
    send_webhook_request,
    sign_payload,
    verify_signature,
)


def test_webhook_signature_round_trip():
    payload = b'{"hello":"world"}'
    secret = "super-secret"
    timestamp = 1710000000
    signature = sign_payload(secret, payload, timestamp)

    assert verify_signature(secret, payload, timestamp, f"v1={signature}")
    assert not verify_signature(secret, payload + b"x", timestamp, f"v1={signature}")


@pytest.mark.parametrize(
    "status_code,error,expected",
    [
        (200, None, "sent"),
        (204, None, "sent"),
        (408, None, "retry"),
        (429, None, "retry"),
        (500, None, "retry"),
        (404, None, "permanent_failed"),
        (None, "timeout", "retry"),
    ],
)
def test_classify_delivery_decision(status_code, error, expected):
    assert classify_delivery_decision(status_code, error) == expected


@pytest.mark.anyio
async def test_send_webhook_request_signs_payload():
    captured = {}

    async def handler(request: httpx.Request):
        captured["headers"] = request.headers
        captured["body"] = await request.aread()
        return httpx.Response(200, text="ok")

    transport = httpx.MockTransport(handler)
    endpoint = WebhookEndpoint(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        name="test",
        url="https://example.com/webhook",
        is_enabled=True,
        secret="secret",
        secret_is_encrypted=False,
        event_types=[],
        headers={"X-Test": "true"},
    )
    payload = {"schema_version": 1, "event_type": "run.failed"}

    async with httpx.AsyncClient(transport=transport) as client:
        response = await send_webhook_request(
            client,
            endpoint=endpoint,
            payload=payload,
            event_id=uuid.uuid4(),
            event_type="run.failed",
        )

    assert response.status_code == 200
    assert "X-Baseliner-Signature" in captured["headers"]
    assert captured["headers"]["X-Test"] == "true"
