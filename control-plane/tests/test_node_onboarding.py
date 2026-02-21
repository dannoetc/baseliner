from __future__ import annotations

import pytest
from baseliner_control_plane.main import (
    create_node_onboarding_token,
    get_node_onboarding_tokens,
    register_node_onboarding,
    revoke_node_onboarding_token,
)
from baseliner_control_plane.models import (
    CreateNodeOnboardingTokenPayload,
    RegisterNodeOnboardingPayload,
)
from fastapi import HTTPException
from pydantic import ValidationError


def test_create_onboarding_token_returns_bootstrap_script(cp_app, cp_state) -> None:
    payload = CreateNodeOnboardingTokenPayload(
        region="us-west-sea",
        maxInstances=120,
        labels={"provider": "linode"},
        ttlSeconds=900,
        bootstrapNodeName="cp-node-01",
    )
    result = create_node_onboarding_token(
        payload=payload,
        state=cp_state,
        settings=cp_app.state.settings,
    )

    assert result.token.startswith("cpnt_")
    assert result.expiresAt.endswith("Z")
    assert "CONTROL_API_BASE_URL" in result.bootstrapScript
    assert result.token in result.bootstrapScript
    assert "cp-node-01" in result.bootstrapScript
    assert "K3S_PRIVATE_IP" in result.bootstrapScript
    assert "--flannel-iface" in result.bootstrapScript
    assert "ufw allow 8472/udp" in result.bootstrapScript


def test_register_node_onboarding_marks_draining_and_applies_labels(cp_app, cp_state) -> None:
    token_result = create_node_onboarding_token(
        payload=CreateNodeOnboardingTokenPayload(
            region="us-west-sea",
            maxInstances=75,
            labels={"provider": "linode", "role": "worker"},
            ttlSeconds=900,
        ),
        state=cp_state,
        settings=cp_app.state.settings,
    )

    detail = register_node_onboarding(
        payload=RegisterNodeOnboardingPayload(
            token=token_result.token,
            name="cpk8s-worker-01",
            address="172.232.187.200",
            labels={"rack": "a1"},
        ),
        state=cp_state,
    )

    assert detail.status == "draining"
    assert detail.region == "us-west-sea"
    assert detail.maxInstances == 75
    assert detail.labels["provider"] == "linode"
    assert detail.labels["role"] == "worker"
    assert detail.labels["rack"] == "a1"
    assert detail.labels["onboarded"] == "true"


def test_onboarding_token_is_single_use(cp_app, cp_state) -> None:
    token_result = create_node_onboarding_token(
        payload=CreateNodeOnboardingTokenPayload(
            region="us-west-sea",
            maxInstances=40,
            labels={},
            ttlSeconds=900,
        ),
        state=cp_state,
        settings=cp_app.state.settings,
    )

    register_node_onboarding(
        payload=RegisterNodeOnboardingPayload(
            token=token_result.token,
            name="cpk8s-worker-02",
            address="172.232.187.201",
            labels={},
        ),
        state=cp_state,
    )

    with pytest.raises(HTTPException) as exc:
        register_node_onboarding(
            payload=RegisterNodeOnboardingPayload(
                token=token_result.token,
                name="cpk8s-worker-03",
                address="172.232.187.202",
                labels={},
            ),
            state=cp_state,
        )

    assert exc.value.status_code == 401
    assert "already used" in str(exc.value.detail)


def test_onboarding_token_list_and_revoke(cp_app, cp_state) -> None:
    token_result = create_node_onboarding_token(
        payload=CreateNodeOnboardingTokenPayload(
            region="us-west-sea",
            maxInstances=10,
            labels={"provider": "linode"},
            ttlSeconds=900,
        ),
        state=cp_state,
        settings=cp_app.state.settings,
    )

    tokens = get_node_onboarding_tokens(state=cp_state)
    created = next(item for item in tokens if item.expiresAt == token_result.expiresAt)
    assert created.status == "active"
    assert created.region == "us-west-sea"
    assert created.maxInstances == 10
    assert created.labels["provider"] == "linode"

    revoked = revoke_node_onboarding_token(token_id=created.id, state=cp_state)
    assert revoked.status == "revoked"
    assert revoked.usedAt is not None


def test_onboarding_token_payload_requires_k3s_pair() -> None:
    with pytest.raises(ValidationError):
        CreateNodeOnboardingTokenPayload(
            region="us-west-sea",
            maxInstances=50,
            labels={},
            k3sUrl="https://control.baseliner.online:6443",
        )
