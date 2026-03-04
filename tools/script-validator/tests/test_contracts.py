from __future__ import annotations

from baseliner_script_validator.contracts import validate_exit_code, validate_output_contract


def test_validate_exit_code_accepts_expected() -> None:
    assert validate_exit_code(0) == []
    assert validate_exit_code(1) == []
    assert validate_exit_code(2) == []


def test_validate_exit_code_rejects_unexpected() -> None:
    errors = validate_exit_code(7)
    assert errors


def test_validate_output_contract_minimal_valid_payload() -> None:
    payload = {
        "script_id": "BLR-TST-001",
        "script_version": "1.0.0",
        "started_at": "2026-03-04T00:00:00Z",
        "finished_at": "2026-03-04T00:00:01Z",
        "mode": "Detect",
        "what_if": True,
        "compliant": True,
        "changed": False,
        "outcome": "ok",
        "summary": "all good",
        "evidence": {},
        "errors": [],
    }
    assert validate_output_contract(payload) == []


def test_validate_output_contract_reports_missing_keys() -> None:
    errors = validate_output_contract({"script_id": "x"})
    assert any("missing required output key" in e for e in errors)
