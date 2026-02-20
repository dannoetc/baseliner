from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent.config import load_config  # noqa: E402


def test_load_config_parses_allowed_servers_and_queue_warn_fields(tmp_path: Path) -> None:
    cfg_path = tmp_path / "agent.toml"
    cfg_path.write_text(
        """
[agent]
server_url = "https://api.example.test"
allowed_server_urls = ["https://api.example.test", "https://api.backup.example.test/"]
queue_warn_depth = 77
queue_warn_oldest_seconds = 900
allow_run_library_script_commands = true
""".strip(),
        encoding="utf-8",
    )

    cfg = load_config(cfg_path, env={})
    assert cfg.server_url == "https://api.example.test"
    assert cfg.allowed_server_urls == [
        "https://api.example.test",
        "https://api.backup.example.test/",
    ]
    assert cfg.queue_warn_depth == 77
    assert cfg.queue_warn_oldest_seconds == 900
    assert cfg.allow_run_library_script_commands is True


def test_load_config_env_overrides_allowlist_and_queue_warnings(tmp_path: Path) -> None:
    cfg_path = tmp_path / "agent.toml"
    cfg_path.write_text(
        """
[agent]
allowed_server_urls = ["https://api.example.test"]
queue_warn_depth = 10
queue_warn_oldest_seconds = 600
""".strip(),
        encoding="utf-8",
    )

    cfg = load_config(
        cfg_path,
        env={
            "BASELINER_ALLOWED_SERVER_URLS": "https://primary.example.test, https://dr.example.test/",
            "BASELINER_QUEUE_WARN_DEPTH": "120",
            "BASELINER_QUEUE_WARN_OLDEST_SECONDS": "3600",
        },
    )

    assert cfg.allowed_server_urls == ["https://primary.example.test", "https://dr.example.test/"]
    assert cfg.queue_warn_depth == 120
    assert cfg.queue_warn_oldest_seconds == 3600
