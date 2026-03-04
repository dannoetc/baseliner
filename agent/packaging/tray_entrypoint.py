from __future__ import annotations

import argparse
import os
from collections.abc import Callable
from pathlib import Path

RunTrayFn = Callable[..., int]
run_tray: RunTrayFn | None = None


def main(argv: list[str] | None = None) -> int:
    from baseliner_agent.config import default_config_path
    from baseliner_agent.ui_broker_client import UI_BROKER_PIPE_NAME

    parser = argparse.ArgumentParser(
        prog="baseliner-tray",
        description="Baseliner tray companion (windowed user-session app)",
    )
    parser.add_argument(
        "--config",
        default=str(default_config_path()),
        help="Agent config path (default: %%ProgramData%%\\Baseliner\\agent.toml)",
    )
    parser.add_argument(
        "--state-dir",
        default="",
        help="Agent state directory (default: config value or %%ProgramData%%\\Baseliner)",
    )
    parser.add_argument(
        "--refresh-seconds",
        type=int,
        default=5,
        help="Tray refresh interval in seconds (default: %(default)s)",
    )
    parser.add_argument(
        "--pipe-name",
        default=UI_BROKER_PIPE_NAME,
        help="UI broker pipe path (default: %(default)s)",
    )

    args = parser.parse_args(argv)
    config_path = Path(str(args.config)).expanduser()

    state_dir_raw = str(args.state_dir or "").strip()
    if state_dir_raw:
        state_dir = state_dir_raw
    else:
        try:
            from baseliner_agent.config import load_config
            from baseliner_agent.state import default_state_dir

            cfg = load_config(config_path)
            state_dir = str(cfg.state_dir or default_state_dir())
        except Exception:
            programdata = os.environ.get("ProgramData") or r"C:\ProgramData"
            state_dir = str(Path(programdata) / "Baseliner")

    if run_tray is None:
        from baseliner_agent.tray_app import run_tray as runtime_tray_fn

        run_tray_fn: RunTrayFn = runtime_tray_fn
    else:
        run_tray_fn = run_tray

    return run_tray_fn(
        state_dir=state_dir,
        config_path=config_path,
        refresh_seconds=max(2, int(args.refresh_seconds)),
        pipe_name=str(args.pipe_name or UI_BROKER_PIPE_NAME),
    )


if __name__ == "__main__":
    raise SystemExit(main())
