from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import cli as cli_module  # noqa: E402
from baseliner_agent.config import AgentConfig  # noqa: E402


def test_assert_server_allowed_no_allowlist() -> None:
    cfg = AgentConfig()
    cli_module._assert_server_allowed("https://api.example.test", cfg)


def test_assert_server_allowed_normalizes_case_and_slash() -> None:
    cfg = AgentConfig(allowed_server_urls=["HTTPS://API.EXAMPLE.TEST/"])
    cli_module._assert_server_allowed("https://api.example.test", cfg)


def test_assert_server_allowed_rejects_non_allowlisted_server() -> None:
    cfg = AgentConfig(allowed_server_urls=["https://api.example.test"])
    with pytest.raises(RuntimeError, match="allowed_server_urls"):
        cli_module._assert_server_allowed("https://other.example.test", cfg)
