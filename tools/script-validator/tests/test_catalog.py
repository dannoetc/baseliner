from __future__ import annotations

from pathlib import Path

import pytest
from baseliner_script_validator.catalog import load_catalog


def test_load_catalog_minimal(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog.yaml"
    catalog.write_text(
        """
name: "test"
version: "v1"
scripts:
  - id: "BLR-TST-001"
    displayName: "Test Script"
    category: "compliance"
    purpose: "test"
    scriptPath: "scripts/test.ps1"
    supportTier: "supported"
    riskLevel: "safe"
    defaultMode: "detect_only"
    requiresElevation: false
    rebootBehavior: "none"
    paramsSchema: {}
    expectedOutputKeys: ["script_id"]
    validationProfiles: ["static", "contract"]
    tags: ["test"]
""",
        encoding="utf-8",
    )
    root, entries = load_catalog(str(catalog))
    assert root["name"] == "test"
    assert len(entries) == 1
    assert entries[0].id == "BLR-TST-001"
    assert entries[0].risk_level == "safe"


def test_load_catalog_rejects_duplicate_ids(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog.yaml"
    catalog.write_text(
        """
name: "dup"
version: "v1"
scripts:
  - id: "BLR-TST-001"
    displayName: "One"
    category: "compliance"
    purpose: "x"
    scriptPath: "scripts/one.ps1"
    validationProfiles: ["static"]
  - id: "BLR-TST-001"
    displayName: "Two"
    category: "compliance"
    purpose: "x"
    scriptPath: "scripts/two.ps1"
    validationProfiles: ["static"]
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate script id"):
        load_catalog(str(catalog))
