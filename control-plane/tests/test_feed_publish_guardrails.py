from __future__ import annotations

import pytest
from baseliner_control_plane import main as main_module
from baseliner_control_plane.main import (
    create_library_item,
    create_revision,
    publish_revision,
    publish_revision_preflight,
)
from baseliner_control_plane.models import (
    CreateLibraryItemPayload,
    CreateRevisionPayload,
    PublishRevisionPayload,
)
from fastapi import HTTPException
from starlette.requests import Request


def test_publish_revision_guardrails_block_and_allow_override(cp_app, cp_state) -> None:
    create_library_item(
        item_type="script",
        payload=CreateLibraryItemPayload(
            name="Deprecated Script",
            supportTier="supported",
            version="1.0.0",
            status="published",
            content='Write-Host "deprecated"',
            language="powershell",
            deprecated=True,
        ),
        settings=cp_app.state.settings,
        request=None,
        state=cp_state,
    )
    draft = create_revision(
        payload=CreateRevisionPayload(
            channel="beta",
            notes="guardrail test",
            scripts=[],
            software=[],
        ),
        state=cp_state,
    )

    preflight = publish_revision_preflight(draft.revision, state=cp_state)
    assert preflight.blocked is True
    assert any(
        issue.reason.lower().startswith("item is marked deprecated") for issue in preflight.issues
    )

    request = Request(scope={"type": "http", "headers": []})
    with pytest.raises(HTTPException) as blocked_exc:
        publish_revision(
            revision=draft.revision,
            request=request,
            payload=PublishRevisionPayload(force=False),
            settings=cp_app.state.settings,
            state=cp_state,
        )
    assert blocked_exc.value.status_code == 409

    published_response = publish_revision(
        revision=draft.revision,
        request=request,
        payload=PublishRevisionPayload(force=True, reason="approved exception"),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert published_response.blocked is True

    audit_items, _ = cp_state.audit(
        search=None,
        action=None,
        instance=None,
        page=1,
        page_size=200,
    )
    actions = [item.action for item in audit_items]
    assert "feed.publish_blocked" in actions
    assert "feed.publish_override" in actions
    assert "feed.publish" in actions


def test_feed_revision_routes_prioritize_preflight() -> None:
    route_paths = [route.path for route in main_module.app.routes if hasattr(route, "path")]
    preflight_idx = route_paths.index("/feed/revisions/{revision}/preflight")
    detail_idx = route_paths.index("/feed/revisions/{channel}/{revision}")
    assert preflight_idx < detail_idx
