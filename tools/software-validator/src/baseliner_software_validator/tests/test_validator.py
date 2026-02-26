from __future__ import annotations

from baseliner_software_validator.validator import _extract_winget_target, build_decision
from baseliner_software_validator.winget import parse_detected_version


def test_extract_winget_target_from_definition_json() -> None:
    detail = {
        "id": "item-1",
        "versions": [
            {
                "version": "1.2.3",
                "wingetId": "Ignored.By.Definition",
                "definitionJson": {
                    "winget": {
                        "package_id": "Git.Git",
                        "source": "winget",
                        "desired_version_mode": "exact",
                        "desired_version": "2.48.1",
                    }
                },
            }
        ],
    }
    target = _extract_winget_target(
        detail,
        version="1.2.3",
        package_id_override=None,
        source_override=None,
    )
    assert target.package_id == "Git.Git"
    assert target.source == "winget"
    assert target.expected_version == "2.48.1"


def test_build_decision_ready() -> None:
    decision = build_decision(
        install_exit_code=0,
        detected=True,
        detected_version="2.48.1",
        expected_version="2.48.1",
        failed_signals=[],
    )
    assert decision.ready_for_validation_decision is True
    assert decision.blocking_reasons == []


def test_build_decision_blocked() -> None:
    decision = build_decision(
        install_exit_code=1,
        detected=False,
        detected_version=None,
        expected_version="2.48.1",
        failed_signals=["winget.install.result"],
    )
    assert decision.ready_for_validation_decision is False
    assert "install_exit_code=1" in decision.blocking_reasons
    assert "detect_failed" in decision.blocking_reasons


def test_parse_detected_version() -> None:
    sample = """
Name             Id         Version   Source
Git              Git.Git    2.48.1   winget
"""
    assert parse_detected_version(sample, "Git.Git") == "2.48.1"
