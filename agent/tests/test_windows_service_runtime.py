from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from baseliner_agent import windows_service as windows_service_module  # noqa: E402


def test_service_run_mode_defaults_to_inproc() -> None:
    assert (
        windows_service_module._service_run_mode_from_env({})
        == windows_service_module.SERVICE_RUN_MODE_INPROC
    )


def test_service_run_mode_allows_childproc_aliases() -> None:
    assert (
        windows_service_module._service_run_mode_from_env(
            {windows_service_module.SERVICE_RUN_MODE_ENV: "childproc"}
        )
        == windows_service_module.SERVICE_RUN_MODE_CHILDPROC
    )
    assert (
        windows_service_module._service_run_mode_from_env(
            {windows_service_module.SERVICE_RUN_MODE_ENV: "legacy"}
        )
        == windows_service_module.SERVICE_RUN_MODE_CHILDPROC
    )


def test_env_int_clamps_and_falls_back() -> None:
    env = {"TEST_INT": "5000"}
    old = dict(windows_service_module.os.environ)
    try:
        windows_service_module.os.environ.update(env)
        assert windows_service_module._env_int("TEST_INT", 10, min_value=1, max_value=100) == 100
        windows_service_module.os.environ["TEST_INT"] = "-5"
        assert windows_service_module._env_int("TEST_INT", 10, min_value=1, max_value=100) == 1
        windows_service_module.os.environ["TEST_INT"] = "bad"
        assert windows_service_module._env_int("TEST_INT", 10, min_value=1, max_value=100) == 10
    finally:
        windows_service_module.os.environ.clear()
        windows_service_module.os.environ.update(old)

