from __future__ import annotations

import pytest
from baseliner_control_plane.main import (
    create_library_item,
    create_revision,
    get_software_validation,
    get_software_validation_queue,
    post_software_validation_evidence,
    publish_revision,
    publish_revision_preflight,
    put_software_validation,
)
from baseliner_control_plane.db import CPLibraryItem
from baseliner_control_plane.models import (
    AddSoftwareValidationEvidencePayload,
    CreateLibraryItemPayload,
    CreateRevisionPayload,
    PublishRevisionPayload,
    UpdateSoftwareValidationPayload,
)
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request


def test_software_validation_lifecycle(cp_app, cp_state) -> None:
    created = create_library_item(
        item_type="software",
        payload=CreateLibraryItemPayload(
            name="Notepad++",
            supportTier="supported",
            version="8.7.1",
            status="published",
        ),
        settings=cp_app.state.settings,
        request=None,
        state=cp_state,
    )

    record = get_software_validation(
        item_id=created.id,
        version="8.7.1",
        state=cp_state,
    )
    assert record.status == "pending"

    updated = put_software_validation(
        item_id=created.id,
        version="8.7.1",
        payload=UpdateSoftwareValidationPayload(
            status="in_testing",
            validationProfile="winget-install-v1",
            decisionSummary="Starting validation run",
            reason="Queue software for testing",
        ),
        settings=cp_app.state.settings,
        request=None,
        state=cp_state,
    )
    assert updated.status == "in_testing"

    with_evidence = post_software_validation_evidence(
        item_id=created.id,
        version="8.7.1",
        payload=AddSoftwareValidationEvidencePayload(
            signalKey="winget.install.result",
            signalValue={"exit_code": 0, "duration_ms": 12000},
            signalLevel="info",
            source="manual",
        ),
        settings=cp_app.state.settings,
        request=None,
        state=cp_state,
    )
    assert len(with_evidence.evidence) == 1

    validated = put_software_validation(
        item_id=created.id,
        version="8.7.1",
        payload=UpdateSoftwareValidationPayload(
            status="validated",
            decisionSummary="Install + detect passed",
            reason="Approve for stable",
        ),
        settings=cp_app.state.settings,
        request=None,
        state=cp_state,
    )
    assert validated.status == "validated"
    assert validated.decidedBy
    assert len(validated.history) >= 2

    queue = get_software_validation_queue(status=None, search=None, state=cp_state)
    assert any(item.itemId == created.id and item.version == "8.7.1" for item in queue)


def test_stable_publish_blocks_unvalidated_software(cp_app, cp_state) -> None:
    create_library_item(
        item_type="software",
        payload=CreateLibraryItemPayload(
            name="7zip",
            supportTier="supported",
            version="24.09",
            status="published",
        ),
        settings=cp_app.state.settings,
        request=None,
        state=cp_state,
    )

    draft = create_revision(
        payload=CreateRevisionPayload(
            channel="stable",
            notes="stable validation gate",
            scripts=[],
            software=[],
        ),
        state=cp_state,
    )

    preflight = publish_revision_preflight(draft.revision, state=cp_state)
    assert preflight.blocked is True
    assert (preflight.blockedUnvalidatedCount or 0) > 0

    request = Request(scope={"type": "http", "headers": []})
    with pytest.raises(HTTPException) as exc:
        publish_revision(
            revision=draft.revision,
            request=request,
            payload=PublishRevisionPayload(force=True, reason="override"),
            settings=cp_app.state.settings,
            state=cp_state,
        )
    assert exc.value.status_code == 409
    assert "stable channel blocked" in str(exc.value.detail)


def test_placeholder_software_name_cannot_be_validated(cp_app, cp_state) -> None:
    created = create_library_item(
        item_type="software",
        payload=CreateLibraryItemPayload(
            name="validation-seed-firefox",
            supportTier="supported",
            version="latest",
            status="draft",
        ),
        settings=cp_app.state.settings,
        request=None,
        state=cp_state,
    )

    with pytest.raises(HTTPException) as exc:
        put_software_validation(
            item_id=created.id,
            version="latest",
            payload=UpdateSoftwareValidationPayload(
                status="validated",
                decisionSummary="attempt to validate placeholder",
                reason="test",
            ),
            settings=cp_app.state.settings,
            request=None,
            state=cp_state,
        )

    assert exc.value.status_code == 400
    assert "placeholder library item names cannot be marked validated" in str(exc.value.detail)


def test_software_validation_queue_route_does_not_collide_with_library_detail(
    cp_app, cp_state
) -> None:
    create_library_item(
        item_type="software",
        payload=CreateLibraryItemPayload(
            name="RouteCollisionGuard",
            supportTier="supported",
            version="1.0.0",
            status="published",
        ),
        settings=cp_app.state.settings,
        request=None,
        state=cp_state,
    )

    with TestClient(cp_app) as client:
        response = client.get(
            "/library/software/validation/queue",
            headers={"X-Control-Admin-Key": cp_app.state.settings.control_admin_key},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert isinstance(body, list)
        assert any(item.get("itemName") == "RouteCollisionGuard" for item in body)


def test_software_validation_queue_uses_pinned_latest_for_legacy_latest_seed(
    cp_app, cp_state
) -> None:
    created = create_library_item(
        item_type="software",
        payload=CreateLibraryItemPayload(
            name="PinnedLatestQueue",
            supportTier="supported",
            version="latest",
            status="published",
            wingetId="Notepad++.Notepad++",
        ),
        settings=cp_app.state.settings,
        request=None,
        state=cp_state,
    )

    with cp_state.db.session() as session:
        row = session.get(CPLibraryItem, created.id)
        assert row is not None
        row.latest_version = "2.52.0"

    queue = get_software_validation_queue(status=None, search=created.id, state=cp_state)
    rows = [item for item in queue if item.itemId == created.id]
    assert rows, "expected queue row for created item"
    assert any(item.version == "2.52.0" for item in rows)
    assert all(item.version != "latest" for item in rows)
