from __future__ import annotations

import pytest
from baseliner_control_plane.db import CPFeedRevision
from baseliner_control_plane.main import (
    create_library_item,
    create_library_version,
    delete_library_item,
    get_library_impact,
    set_library_latest,
    update_library_item,
    validate_script,
)
from baseliner_control_plane.models import (
    CreateLibraryItemPayload,
    CreateLibraryVersionPayload,
    ScriptValidationPayload,
    SetLibraryLatestPayload,
    UpdateLibraryItemPayload,
)
from fastapi import HTTPException


def test_library_management_crud_flow(cp_app, cp_state) -> None:
    created = create_library_item(
        item_type="script",
        payload=CreateLibraryItemPayload(
            name="Node Diagnostics",
            supportTier="supported",
            description="Collect host diagnostics",
            tags=["ops", "diagnostics"],
            version="1.0.0",
            status="draft",
            notes="Initial draft",
            content='Write-Host "diag"',
            language="powershell",
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert created.type == "script"
    assert created.latestVersion == "1.0.0"
    assert created.tags == ["ops", "diagnostics"]

    updated = update_library_item(
        item_type="script",
        item_id=created.id,
        payload=UpdateLibraryItemPayload(
            name="Node Diagnostics v2",
            supportTier="community",
            deprecated=False,
            tags=["ops", "diag"],
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert updated.name == "Node Diagnostics v2"
    assert updated.supportTier == "community"
    assert updated.tags == ["ops", "diag"]

    with_version = create_library_version(
        item_type="script",
        item_id=created.id,
        payload=CreateLibraryVersionPayload(
            version="1.1.0",
            status="published",
            notes="Promote to published",
            content='Write-Host "diag v1.1"',
            language="powershell",
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert with_version.latestVersion == "1.1.0"
    assert any(entry.version == "1.1.0" for entry in with_version.versions)

    latest = set_library_latest(
        item_type="script",
        item_id=created.id,
        payload=SetLibraryLatestPayload(version="1.0.0"),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert latest.latestVersion == "1.0.0"

    result = delete_library_item(
        item_type="script",
        item_id=created.id,
        settings=cp_app.state.settings,
        state=cp_state,
    )
    assert result["status"] == "deleted"

    with pytest.raises(HTTPException) as exc:
        update_library_item(
            item_type="script",
            item_id=created.id,
            payload=UpdateLibraryItemPayload(name="gone"),
            settings=cp_app.state.settings,
            state=cp_state,
        )
    assert exc.value.status_code == 404


def test_library_impact_and_script_validation(cp_app, cp_state) -> None:
    created = create_library_item(
        item_type="script",
        payload=CreateLibraryItemPayload(
            name="Impact Script",
            supportTier="supported",
            version="1.0.0",
            status="published",
            content='Write-Host "impact"',
            language="powershell",
        ),
        settings=cp_app.state.settings,
        state=cp_state,
    )
    revision = cp_state.create_revision(
        channel="stable",
        notes="impact test",
        scripts_count=1,
        software_count=0,
    )
    with cp_state.db.session() as session:
        row = session.get(CPFeedRevision, revision)
        assert row is not None
        row.scripts_json = [created.model_dump()]

    impact = get_library_impact(item_type="script", item_id=created.id, state=cp_state)
    assert impact.itemId == created.id
    assert impact.referenceCount >= 1

    result = validate_script(
        payload=ScriptValidationPayload(content='Invoke-Expression "Write-Host test"; rm -rf /'),
        state=cp_state,
    )
    assert any("risky pattern" in item.lower() for item in result.warnings)
    assert any("blocked pattern" in item.lower() for item in result.errors)
