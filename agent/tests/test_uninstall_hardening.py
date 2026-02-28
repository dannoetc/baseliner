from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from baseliner_agent.uninstall_hardening import (  # noqa: E402
    build_uninstall_policy,
    execute_with_retry,
)


@dataclass
class _Result:
    exit_code: int
    stdout: str = ""
    stderr: str = ""


def test_build_policy_defaults_disabled(monkeypatch) -> None:
    monkeypatch.delenv("BASELINER_UNINSTALL_HARDENING_ENABLED", raising=False)
    policy = build_uninstall_policy({}, fallback_timeout_seconds=900)
    assert policy.enabled is False
    assert policy.max_attempts == 1
    assert policy.timeout_seconds == 900


def test_build_policy_defaults_enabled(monkeypatch) -> None:
    monkeypatch.setenv("BASELINER_UNINSTALL_HARDENING_ENABLED", "1")
    policy = build_uninstall_policy({}, fallback_timeout_seconds=900)
    assert policy.enabled is True
    assert policy.max_attempts == 2
    assert policy.backoff_seconds == 15.0


def test_execute_with_retry_exhausts(monkeypatch) -> None:
    monkeypatch.setenv("BASELINER_UNINSTALL_HARDENING_ENABLED", "1")
    policy = build_uninstall_policy(
        {
            "uninstall_retry_max_attempts": 2,
            "uninstall_retry_backoff_seconds": 1,
            "uninstall_retry_jitter_seconds": 0,
        },
        fallback_timeout_seconds=120,
    )
    calls = {"count": 0}

    def op(timeout_s: int) -> _Result:
        calls["count"] += 1
        return _Result(exit_code=1, stderr=f"attempt={calls['count']}")

    result = execute_with_retry(
        operation=op,
        policy=policy,
        get_exit_code=lambda r: r.exit_code,
        get_stdout=lambda r: r.stdout,
        get_stderr=lambda r: r.stderr,
        clean_output=lambda s: s,
        sleep_fn=lambda _s: None,
    )

    assert calls["count"] == 2
    assert result.exhausted_retries is True
    assert result.final_exit_code == 1
    assert result.final_classification == "transient"
    assert len(result.attempts) == 2
