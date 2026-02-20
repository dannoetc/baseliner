from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import reporting  # noqa: E402


def test_queue_warning_config_respects_runtime_configuration(monkeypatch) -> None:
    monkeypatch.delenv("BASELINER_QUEUE_WARN_DEPTH", raising=False)
    monkeypatch.delenv("BASELINER_QUEUE_WARN_OLDEST_SECONDS", raising=False)

    reporting.configure_queue_warnings(warn_depth=55, warn_oldest_seconds=1800)
    cfg = reporting.queue_warning_config()
    assert cfg["warn_depth"] == 55
    assert cfg["warn_oldest_seconds"] == 1800


def test_queue_warning_config_env_override(monkeypatch) -> None:
    reporting.configure_queue_warnings(warn_depth=55, warn_oldest_seconds=1800)
    monkeypatch.setenv("BASELINER_QUEUE_WARN_DEPTH", "250")
    monkeypatch.setenv("BASELINER_QUEUE_WARN_OLDEST_SECONDS", "7200")

    cfg = reporting.queue_warning_config()
    assert cfg["warn_depth"] == 250
    assert cfg["warn_oldest_seconds"] == 7200


def test_queue_snapshot_includes_depth_and_oldest_age(monkeypatch) -> None:
    class _FakePath:
        def __init__(self, mtime: int) -> None:
            self._mtime = mtime

        def stat(self):  # noqa: ANN201
            return type("S", (), {"st_mtime": self._mtime})()

    monkeypatch.setattr(
        reporting,
        "iter_queued_reports",
        lambda *_args, **_kwargs: [_FakePath(100), _FakePath(130)],
    )
    monkeypatch.setattr(reporting.time, "time", lambda: 200)

    snap = reporting.queue_snapshot("C:\\ProgramData\\Baseliner")
    assert snap["depth"] == 2
    assert snap["oldest_age_seconds"] == 100
