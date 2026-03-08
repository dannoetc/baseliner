from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from baseliner_server.core.policy_validation import validate_and_normalize_document
from baseliner_server.services.compliance_controls import baseline_pack_coverage

TARGET_PACKS: dict[str, str] = {
    "CIS-Controls-v8": "Baseline Pack - CIS Controls v8.1",
    "NIST-800-53": "Baseline Pack - NIST 800-53 Rev. 5",
}


def _load_generator_module() -> ModuleType:
    script_path = (
        Path(__file__).resolve().parents[2] / "scripts" / "generate_baseline_compliance_packs.py"
    )
    spec = importlib.util.spec_from_file_location("generate_baseline_compliance_packs", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _find_pack(module: ModuleType, name: str) -> dict:
    for pack in module.PACKS:
        if pack.get("name") == name:
            return pack
    raise AssertionError(f"pack not found: {name}")


@pytest.mark.parametrize(("framework", "pack_name"), TARGET_PACKS.items())
def test_generated_pack_documents_validate_and_are_fully_mapped(framework: str, pack_name: str):
    module = _load_generator_module()
    pack = _find_pack(module, pack_name)

    document = module._build_document(pack)
    assert document["baseline_pack"]["frameworks"] == [framework]

    normalized = validate_and_normalize_document(document)
    coverage = baseline_pack_coverage(normalized)

    assert coverage["complete"] is True
    assert coverage["unmapped_resources"] == 0
    assert coverage["mapped_resources"] == coverage["total_resources"]
    assert 12 <= int(coverage["total_resources"]) <= 20

    for resource in normalized["resources"]:
        controls = resource.get("controls")
        assert isinstance(controls, list) and controls
        for control in controls:
            assert control["framework"] == framework
            assert control["severity"] in {"critical", "high", "medium", "low"}
            assert str(control.get("description") or "").strip()
            references = control.get("references")
            assert isinstance(references, list) and references
            tags = control.get("tags")
            assert isinstance(tags, list) and tags


@pytest.mark.parametrize(("framework", "pack_name"), TARGET_PACKS.items())
def test_generated_pack_upserts_and_compliance_validation_reports_complete_coverage(
    client, admin_headers, framework: str, pack_name: str
):
    module = _load_generator_module()
    pack = _find_pack(module, pack_name)
    payload = {
        "name": f"{pack['name']} [test]",
        "description": pack["description"],
        "schema_version": pack.get("schema_version", "1"),
        "is_active": True,
        "document": module._build_document(pack),
    }

    upsert = client.post("/api/v1/admin/policies", headers=admin_headers, json=payload)
    assert upsert.status_code == 200, upsert.text
    policy_id = upsert.json()["policy_id"]

    detail = client.get(f"/api/v1/admin/policies/{policy_id}", headers=admin_headers)
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["is_baseline_pack"] is True
    assert detail_body["baseline_frameworks"] == [framework]
    assert detail_body["baseline_pack_coverage"]["complete"] is True
    assert detail_body["baseline_pack_coverage"]["unmapped_resources"] == 0

    validated = client.post(
        f"/api/v1/admin/policies/{policy_id}/compliance-validate",
        headers=admin_headers,
    )
    assert validated.status_code == 200, validated.text
    body = validated.json()
    assert body["is_baseline_pack"] is True
    assert body["baseline_frameworks"] == [framework]
    assert body["baseline_pack_coverage"]["complete"] is True
    assert body["baseline_pack_coverage"]["unmapped_resources"] == 0
    assert body["errors"] == []


def test_generated_cis_and_nist_packs_have_no_unmapped_resources() -> None:
    module = _load_generator_module()
    for pack_name in TARGET_PACKS.values():
        pack = _find_pack(module, pack_name)
        coverage = baseline_pack_coverage(module._build_document(pack))
        assert coverage["complete"] is True
        assert coverage["unmapped_resources"] == 0
