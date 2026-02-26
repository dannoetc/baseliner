from __future__ import annotations

import pytest
from baseliner_software_validator.catalog import load_catalog


def test_load_catalog_success(tmp_path) -> None:
    path = tmp_path / "catalog.yaml"
    path.write_text(
        """
name: test
software:
  - displayName: Mozilla Firefox
    wingetId: Mozilla.Firefox
    category: browser
    priority: P0
""".strip(),
        encoding="utf-8",
    )
    entries = load_catalog(str(path))
    assert len(entries) == 1
    assert entries[0].display_name == "Mozilla Firefox"
    assert entries[0].winget_id == "Mozilla.Firefox"
    assert entries[0].validation_profile == "winget-install-v1"


def test_load_catalog_requires_display_name(tmp_path) -> None:
    path = tmp_path / "catalog.yaml"
    path.write_text(
        """
software:
  - wingetId: Mozilla.Firefox
    category: browser
    priority: P0
""".strip(),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="displayName is required"):
        load_catalog(str(path))
