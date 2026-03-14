from __future__ import annotations

import pytest
from baseliner_control_plane.data import ControlPlaneState
from baseliner_control_plane.provisioning import ProvisionResult


def test_force_sync_tenant_api_mode_records_warning_when_admin_key_missing(
    cp_state: ControlPlaneState,
) -> None:
    items, _ = cp_state.get_instances(
        search=None,
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=100,
    )
    target = next(item for item in items if item.environment == "prod")
    cp_state.control_action_mode = "tenant_api"
    cp_state.control_tenant_admin_key = ""

    cp_state.trigger_sync(
        instance_id=target.id,
        reason="test tenant sync",
        force=True,
    )

    detail = cp_state.get_instance(target.id)
    assert detail.syncStatus == "synced"
    assert (
        detail.feedStatus.lastError
        == "feed sync failed: missing CONTROL_TENANT_ADMIN_KEY"
    )
    assert any(
        "Sync completed with warnings (test tenant sync): feed sync failed: missing CONTROL_TENANT_ADMIN_KEY"
        in event.message
        for event in detail.recentEvents
    )


def test_environment_sync_keeps_rollout_synced_when_tenant_feed_refresh_warns(
    cp_state: ControlPlaneState,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cp_state.control_action_mode = "tenant_api"
    cp_state.control_tenant_admin_key = "test-key"

    def _raise_sync_error(*_args, **_kwargs) -> str | None:
        raise RuntimeError("tenant sync failed")

    monkeypatch.setattr(cp_state, "_sync_instance_via_tenant_api", _raise_sync_error)

    result = cp_state.trigger_environment_sync(
        environment="prod",
        reason="tenant action test",
        force=True,
    )

    assert result.failed == 0
    assert result.updated >= 1

    items, _ = cp_state.get_instances(
        search=None,
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=100,
    )
    target = next(item for item in items if item.environment == "prod")
    detail = cp_state.get_instance(target.id)
    assert detail.syncStatus == "synced"
    assert "feed sync failed: tenant sync failed" in (detail.feedStatus.lastError or "")
    assert any(
        "Sync completed with warnings (tenant action test): feed sync failed: tenant sync failed"
        in event.message
        for event in detail.recentEvents
    )


def test_force_environment_sync_runs_image_refresh(
    cp_state: ControlPlaneState,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cp_state.control_action_mode = "tenant_api"
    cp_state.control_tenant_admin_key = "test-key"

    monkeypatch.setattr(cp_state, "_sync_instance_via_tenant_api", lambda _row: "rev-test")
    calls: list[str] = []

    def _refresh_instance_release(_self, **kwargs):
        calls.append(str(kwargs.get("slug", "")))
        return ProvisionResult(ok=True, command=[], output="", steps=[])

    monkeypatch.setattr(
        type(cp_state.provisioning),
        "refresh_instance_release",
        _refresh_instance_release,
    )

    result = cp_state.trigger_environment_sync(
        environment="prod",
        reason="tenant action test",
        force=True,
    )

    assert result.updated >= 1
    assert calls


def test_force_environment_sync_surfaces_image_refresh_failures(
    cp_state: ControlPlaneState,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cp_state.control_action_mode = "tenant_api"
    cp_state.control_tenant_admin_key = "test-key"
    monkeypatch.setattr(cp_state, "_sync_instance_via_tenant_api", lambda _row: "rev-test")

    def _fail_refresh(_self, **_kwargs):
        raise RuntimeError("rollout command failed")

    monkeypatch.setattr(type(cp_state.provisioning), "refresh_instance_release", _fail_refresh)

    result = cp_state.trigger_environment_sync(
        environment="prod",
        reason="tenant action test",
        force=True,
    )

    assert result.failed >= 1
    assert any("image rollout failed" in reason for reason in result.failureReasons.values())


def test_set_freeze_raises_for_tenant_action_failure(
    cp_state: ControlPlaneState,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    items, _ = cp_state.get_instances(
        search=None,
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=100,
    )
    target = next(item for item in items if item.environment == "prod")
    cp_state.control_action_mode = "tenant_api"
    cp_state.control_tenant_admin_key = "test-key"

    def _raise_freeze_error(*_args, **_kwargs) -> None:
        raise RuntimeError("tenant freeze failed")

    monkeypatch.setattr(cp_state, "_set_instance_freeze_via_tenant_api", _raise_freeze_error)

    with pytest.raises(RuntimeError, match="tenant freeze failed"):
        cp_state.set_freeze(
            instance_id=target.id,
            frozen=True,
            reason="test",
        )


def test_set_freeze_idempotency_key_deduplicates_action(cp_state: ControlPlaneState) -> None:
    items, _ = cp_state.get_instances(
        search=None,
        health=None,
        sync_status=None,
        channel=None,
        region=None,
        page=1,
        page_size=100,
    )
    target = next(item for item in items if item.environment == "prod")
    key = "freeze-idem-1"

    cp_state.set_freeze(
        instance_id=target.id,
        frozen=True,
        reason="first call",
        idempotency_key=key,
    )
    cp_state.set_freeze(
        instance_id=target.id,
        frozen=True,
        reason="duplicate call",
        idempotency_key=key,
    )

    entries, _ = cp_state.audit(
        search=None,
        action="instance.freeze",
        instance=target.id,
        page=1,
        page_size=100,
    )
    matches = [entry for entry in entries if (entry.metadata or {}).get("idempotency_key") == key]
    assert len(matches) == 1
