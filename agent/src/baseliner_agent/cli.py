import argparse
import json
import os
import random
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .agent import enroll_device, heartbeat_once, run_once
from .agent_health import build_health, write_health
from .ca_bundle import ensure_ca_bundle
from .config import default_config_path, load_config, merge_tags
from .enroll_utils import derive_bulk_enroll_token
from .reporting import configure_queue_warnings
from .state import AgentState, default_state_dir
from .support_bundle import create_support_bundle, default_bundle_path
from .winget import configure_winget, configure_winget_diagnostics
from .winget_bootstrap import WingetBootstrapConfig, configure_winget_bootstrap


def main(argv: list[str] | None = None) -> int:
    # Pre-parse only to capture --config early
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--config", default=os.environ.get("BASELINER_CONFIG", ""))
    # `--service` is used to explicitly dispatch into the pywin32 service harness.
    pre.add_argument("--service", action="store_true", help="Run as Windows Service (pywin32)")
    pre_args, _ = pre.parse_known_args(argv)

    cfg_path = Path(pre_args.config).expanduser() if pre_args.config else default_config_path()
    cfg = load_config(cfg_path)

    # Check if we should run in service mode:
    # 1. Explicit --service flag passed
    # 2. BASELINER_RUN_AS_SERVICE environment variable set
    if getattr(pre_args, "service", False) or os.environ.get(
        "BASELINER_RUN_AS_SERVICE", ""
    ).lower() in {"1", "true", "yes"}:
        try:
            from . import windows_service

            windows_service.run_service()
            return 0
        except Exception as e:
            print(f"[ERROR] Service dispatch failed: {e}", file=sys.stderr)
            return 1

    exit_on_ca_failure = os.environ.get("BASELINER_CA_BUNDLE_EXIT_ON_FAILURE", "").strip()
    ensure_ca_bundle(exit_on_failure=exit_on_ca_failure in {"1", "true", "TRUE", "yes", "YES"})

    # Apply winget config ASAP so agent run uses SYSTEM-safe winget path if configured.
    configure_winget(getattr(cfg, "winget_path", None))
    configure_winget_diagnostics(getattr(cfg, "winget_diagnostics_verbose", False))
    configure_winget_bootstrap(
        WingetBootstrapConfig(
            mode=getattr(cfg, "winget_bootstrap_mode", "admin_approve"),
            url=getattr(cfg, "winget_bootstrap_url", None),
            sha256=getattr(cfg, "winget_bootstrap_sha256", None),
            local_path=getattr(cfg, "winget_bootstrap_local_path", None),
            allow_insecure=bool(getattr(cfg, "winget_bootstrap_allow_insecure", False)),
        )
    )
    configure_queue_warnings(
        warn_depth=int(getattr(cfg, "queue_warn_depth", 100)),
        warn_oldest_seconds=int(getattr(cfg, "queue_warn_oldest_seconds", 7200)),
    )

    # Configure EventLog
    try:
        from . import windows_eventlog

        windows_eventlog.configure_eventlog(
            enabled=getattr(cfg, "eventlog_enabled", True),
            level=getattr(cfg, "eventlog_level", "info"),
            heartbeat_enabled=getattr(cfg, "eventlog_heartbeat_enabled", False),
            min_run_summary_interval_seconds=getattr(
                cfg, "eventlog_min_run_summary_interval_seconds", 300
            ),
        )
    except Exception:
        pass  # EventLog is optional; don't fail if unavailable

    parser = argparse.ArgumentParser(
        prog="baseliner-agent", description="Baseliner Windows agent (MVP)"
    )
    parser.add_argument(
        "--config",
        default=str(cfg_path),
        help="Config file path (default: %%ProgramData%%\\Baseliner\\agent.toml)",
    )
    parser.add_argument(
        "--state-dir",
        default=str(cfg.state_dir or default_state_dir()),
        help="State directory (default: %%ProgramData%%\\Baseliner)",
    )

    sub = parser.add_subparsers(dest="cmd", required=True)

    # CONFIG
    p_cfg = sub.add_parser("config", help="Configuration utilities (show resolved config)")
    cfg_sub = p_cfg.add_subparsers(dest="config_cmd", required=True)
    cfg_sub.add_parser("show", help="Print resolved configuration (secrets redacted)")

    # HEALTH
    p_h = sub.add_parser("health", help="Agent health utilities (health.json)")
    h_sub = p_h.add_subparsers(dest="health_cmd", required=True)
    h_sub.add_parser("show", help="Print current agent health JSON (computed locally)")
    h_write = h_sub.add_parser("write", help="Write health.json to state dir (atomic)")
    h_write.add_argument(
        "--path", default="", help="Optional output path (default: <state-dir>\\health.json)"
    )

    # ENROLL
    p_enroll = sub.add_parser(
        "enroll", help="Enroll this device using a single-use or bulk enrollment token"
    )
    p_enroll.add_argument(
        "--server",
        required=(cfg.server_url is None),
        default=cfg.server_url,
        help="Baseliner server base URL (e.g. http://localhost:8000)",
    )
    p_enroll.add_argument(
        "--enroll-token",
        required=False,
        default=cfg.enroll_token,
        help="Single-use enroll token minted by admin endpoint",
    )
    p_enroll.add_argument(
        "--bulk-token-id",
        required=False,
        default=getattr(cfg, "bulk_token_id", None),
        help="Bulk enroll token id (combine with --bulk-secret to derive an enroll token)",
    )
    p_enroll.add_argument(
        "--bulk-secret",
        required=False,
        default=getattr(cfg, "bulk_secret", None),
        help="Bulk enroll token secret (combine with --bulk-token-id to derive an enroll token)",
    )
    p_enroll.add_argument(
        "--device-key", required=True, help="Stable unique device key (e.g. hostname or asset tag)"
    )
    p_enroll.add_argument(
        "--tenant-id",
        required=False,
        default=getattr(cfg, "tenant_id", None),
        help="Tenant id for multi-tenant enrollments (overrides config)",
    )
    p_enroll.add_argument(
        "--tags",
        default="",
        help="Comma-separated tags as key=value pairs (e.g. env=dev,site=denver)",
    )

    # RUN-ONCE
    p_run = sub.add_parser("run-once", help="Fetch effective policy and execute it once")
    p_run.add_argument(
        "--server",
        required=(cfg.server_url is None),
        default=cfg.server_url,
        help="Baseliner server base URL (e.g. http://localhost:8000)",
    )
    p_run.add_argument(
        "--force", action="store_true", help="Run even if effectivePolicyHash unchanged"
    )

    # RUN-LOOP
    p_loop = sub.add_parser(
        "run-loop", help="Run continuously: apply on an interval (optional heartbeat)"
    )
    p_loop.add_argument(
        "--server",
        required=(cfg.server_url is None),
        default=cfg.server_url,
        help="Baseliner server base URL (e.g. http://localhost:8000)",
    )
    p_loop.add_argument(
        "--interval",
        type=int,
        default=cfg.poll_interval_seconds,
        help="Apply interval in seconds (default: %(default)s)",
    )
    p_loop.add_argument(
        "--heartbeat-interval",
        type=int,
        default=cfg.heartbeat_interval_seconds,
        help="If set > 0, post heartbeat runs on this interval in seconds (default: %(default)s)",
    )
    p_loop.add_argument(
        "--command-poll-interval",
        type=int,
        default=getattr(cfg, "command_poll_interval_seconds", 10),
        help="Poll for remote commands on this interval in seconds (default: %(default)s)",
    )
    p_loop.add_argument(
        "--jitter",
        type=int,
        default=cfg.jitter_seconds,
        help="Random extra sleep added each cycle in seconds (default: %(default)s)",
    )
    p_loop.add_argument(
        "--force", action="store_true", help="Run even if effectivePolicyHash unchanged"
    )

    # STATUS
    p_status = sub.add_parser("status", help="Show agent status (enrollment, service, health)")
    p_status.add_argument(
        "--json", action="store_true", help="Output status as JSON instead of human-readable text"
    )

    # TRAY
    p_tray = sub.add_parser("tray", help="Run tray companion UI (Windows interactive session)")
    p_tray.add_argument(
        "--refresh-seconds",
        type=int,
        default=5,
        help="Tray refresh interval in seconds (default: %(default)s)",
    )
    p_tray.add_argument(
        "--pipe-name",
        default="",
        help="Override UI broker named pipe path (default: \\\\.\\pipe\\BaselinerAgent.Ui.v1)",
    )

    # TRAY-STATUS
    p_tray_status = sub.add_parser(
        "tray-status",
        help="Print normalized tray snapshot (default JSON)",
    )
    p_tray_status.add_argument(
        "--text",
        action="store_true",
        help="Output as human-readable text instead of JSON.",
    )

    # UI-BROKER
    p_broker = sub.add_parser("ui-broker", help="Query local UI broker over named pipe")
    p_broker.add_argument(
        "--method",
        default="Ping",
        choices=["Ping", "GetSnapshot", "GetDiagnostics"],
        help="UI broker method (default: %(default)s)",
    )
    p_broker.add_argument(
        "--pipe-name",
        default="",
        help="Override broker named pipe path",
    )
    p_broker.add_argument(
        "--timeout-ms",
        type=int,
        default=3000,
        help="Pipe wait timeout in milliseconds (default: %(default)s)",
    )

    # SUPPORT-BUNDLE
    p_sb = sub.add_parser(
        "support-bundle",
        help="Create a zip support bundle for troubleshooting (logs/state/redacted config)",
    )
    p_sb.add_argument(
        "--out",
        default="",
        help="Output zip path (default: <state-dir>\\support-bundle-<host>-<timestamp>.zip)",
    )
    p_sb.add_argument(
        "--since-hours",
        type=int,
        default=24,
        help=(
            "Include run logs / queued reports modified within the last N hours (default: %(default)s)"
        ),
    )
    p_sb.add_argument(
        "--max-run-logs",
        type=int,
        default=50,
        help="Max number of per-run JSONL logs to include (default: %(default)s)",
    )
    p_sb.add_argument(
        "--no-queue",
        action="store_true",
        help="Exclude queued reports from the bundle",
    )

    args = parser.parse_args(argv)
    state_dir = os.path.abspath(args.state_dir)

    try:
        if args.cmd == "config" and args.config_cmd == "show":
            cfg2 = load_config(Path(args.config).expanduser())
            if not cfg2.state_dir:
                cfg2.state_dir = str(default_state_dir())
            configure_winget(getattr(cfg2, "winget_path", None))
            configure_winget_diagnostics(getattr(cfg2, "winget_diagnostics_verbose", False))
            print(json.dumps(_redact_config_for_print(cfg2), indent=2, sort_keys=True))
            return 0

        if args.cmd == "health":
            st = AgentState.load(state_dir)
            if args.health_cmd == "show":
                print(json.dumps(build_health(state_dir, state=st), indent=2, sort_keys=True))
                return 0
            if args.health_cmd == "write":
                out = args.path.strip() or None
                path = write_health(state_dir, state=st, path=out)
                print(str(path))
                return 0

        if args.cmd == "status":
            from .status import run_status

            return run_status(
                state_dir, Path(args.config).expanduser(), json_output=bool(args.json)
            )

        if args.cmd == "tray":
            from .tray_app import run_tray
            from .ui_broker import UI_BROKER_PIPE_NAME

            return run_tray(
                state_dir=state_dir,
                config_path=Path(args.config).expanduser(),
                refresh_seconds=max(2, int(args.refresh_seconds)),
                pipe_name=str(args.pipe_name or UI_BROKER_PIPE_NAME),
            )

        if args.cmd == "tray-status":
            from .ui_snapshot import collect_ui_snapshot, format_snapshot_text

            snap = collect_ui_snapshot(
                state_dir=state_dir,
                config_path=Path(args.config).expanduser(),
            )
            if bool(args.text):
                print(format_snapshot_text(snap))
            else:
                print(json.dumps(snap, indent=2, sort_keys=True))
            return 0

        if args.cmd == "ui-broker":
            from .ui_broker import UI_BROKER_PIPE_NAME, request_ui_broker

            response = request_ui_broker(
                method=str(args.method),
                pipe_name=str(args.pipe_name or UI_BROKER_PIPE_NAME),
                timeout_ms=max(100, int(args.timeout_ms)),
            )
            print(json.dumps(response, indent=2, sort_keys=True))
            return 0

        if args.cmd == "enroll":
            _assert_server_allowed(args.server, cfg)
            tags_cli = _parse_tags(args.tags)
            tags = merge_tags(cfg.tags, tags_cli)
            if args.enroll_token and (args.bulk_token_id or args.bulk_secret):
                print(
                    "[ERROR] Use either --enroll-token or the --bulk-token-id/--bulk-secret pair",
                    file=sys.stderr,
                )
                return 2
            if (args.bulk_token_id and not args.bulk_secret) or (
                args.bulk_secret and not args.bulk_token_id
            ):
                print(
                    "[ERROR] --bulk-token-id and --bulk-secret must be provided together",
                    file=sys.stderr,
                )
                return 2
            enroll_token = _resolve_enroll_token(
                enroll_token=args.enroll_token,
                bulk_token_id=args.bulk_token_id,
                bulk_secret=args.bulk_secret,
                device_key=args.device_key,
            )
            if not enroll_token:
                print(
                    "[ERROR] Provide --enroll-token or both --bulk-token-id and --bulk-secret",
                    file=sys.stderr,
                )
                return 2
            try:
                enroll_device(
                    server=args.server,
                    enroll_token=enroll_token,
                    device_key=args.device_key,
                    tags=tags,
                    state_dir=state_dir,
                    tenant_id=args.tenant_id,
                )
            except Exception as e:
                # Emit EventLog for enrollment failure
                try:
                    from . import windows_eventlog

                    windows_eventlog.emit_error(
                        1101, "Device enrollment failed", {"device_key": args.device_key}, exc=e
                    )
                except Exception:
                    pass
                raise
            return 0

        if args.cmd == "run-once":
            _assert_server_allowed(args.server, cfg)
            _auto_enroll_if_needed(server=args.server, state_dir=state_dir, cfg=cfg)
            _warn_if_token_acl_broad(state_dir)
            run_once(server=args.server, state_dir=state_dir, force=bool(args.force))
            return 0

        if args.cmd == "run-loop":
            _assert_server_allowed(args.server, cfg)
            _auto_enroll_if_needed(server=args.server, state_dir=state_dir, cfg=cfg)
            _warn_if_token_acl_broad(state_dir)
            _run_loop(
                server=args.server,
                state_dir=state_dir,
                apply_interval=int(args.interval),
                heartbeat_interval=int(args.heartbeat_interval),
                command_poll_interval=int(args.command_poll_interval),
                command_burst_repoll_limit=int(getattr(cfg, "command_burst_repoll_limit", 2)),
                command_burst_repoll_delay_seconds=int(
                    getattr(cfg, "command_burst_repoll_delay_seconds", 1)
                ),
                jitter=int(args.jitter),
                force=bool(args.force),
                allow_run_library_script_commands=bool(
                    getattr(cfg, "allow_run_library_script_commands", False)
                ),
            )
            return 0

        if args.cmd == "support-bundle":
            cfg2 = load_config(Path(args.config).expanduser())
            if not cfg2.state_dir:
                cfg2.state_dir = str(default_state_dir())
            configure_winget_diagnostics(getattr(cfg2, "winget_diagnostics_verbose", False))

            out_path = args.out.strip() or ""
            out = Path(out_path).expanduser() if out_path else default_bundle_path(state_dir)

            bundle = create_support_bundle(
                state_dir=state_dir,
                out_path=str(out),
                since_hours=int(args.since_hours),
                max_run_logs=int(args.max_run_logs),
                include_queue=(not bool(args.no_queue)),
                include_config_redacted=_redact_config_for_print(cfg2),
                winget_path_hint=getattr(cfg2, "winget_path", None),
                config_path=Path(args.config).expanduser(),
            )
            print(str(bundle))
            return 0

        parser.print_help()
        return 2
    except KeyboardInterrupt:
        print("Cancelled.")
        return 130
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1


def _run_loop(
    *,
    server: str,
    state_dir: str,
    apply_interval: int,
    heartbeat_interval: int,
    command_poll_interval: int,
    command_burst_repoll_limit: int = 2,
    command_burst_repoll_delay_seconds: int = 1,
    jitter: int,
    force: bool,
    allow_run_library_script_commands: bool,
) -> None:
    apply_interval = max(1, int(apply_interval))
    heartbeat_interval = max(0, int(heartbeat_interval))
    command_poll_interval = max(1, int(command_poll_interval))
    command_burst_repoll_limit = max(0, int(command_burst_repoll_limit))
    command_burst_repoll_delay_seconds = max(0, int(command_burst_repoll_delay_seconds))
    jitter = max(0, int(jitter))

    print(
        f"[baseliner-agent] run-loop: apply_interval={apply_interval}s "
        f"heartbeat_interval={heartbeat_interval}s "
        f"command_poll_interval={command_poll_interval}s "
        f"command_burst_repoll_limit={command_burst_repoll_limit} "
        f"command_burst_repoll_delay={command_burst_repoll_delay_seconds}s "
        f"jitter={jitter}s server={server}"
    )

    # One-time startup jitter (helps avoid thundering herd at boot)
    if jitter > 0:
        startup = random.randint(0, jitter)
        if startup > 0:
            print(f"[baseliner-agent] run-loop: startup_jitter_sleep={startup}s")
            time.sleep(startup)

    next_apply = time.time()
    next_hb: float | None = time.time() if heartbeat_interval > 0 else None
    next_cmd: float = time.time()
    command_burst_used = 0
    apply_failures = 0

    while True:
        now = time.time()

        # Device command queue polling (remote triggers / one-off tasks).
        if now >= next_cmd:
            try:
                from baseliner_agent.device_commands import process_device_commands_once

                processed_command = process_device_commands_once(
                    server=server,
                    state_dir=state_dir,
                    allow_run_library_script_commands=allow_run_library_script_commands,
                )
                if processed_command and command_burst_used < command_burst_repoll_limit:
                    command_burst_used += 1
                    next_cmd = time.time() + command_burst_repoll_delay_seconds
                else:
                    command_burst_used = 0
                    next_cmd = time.time() + _sleep_with_jitter(command_poll_interval, jitter)
            except Exception:
                command_burst_used = 0
                next_cmd = time.time() + _sleep_with_jitter(command_poll_interval, jitter)

        # Heartbeat: keeps server last_seen fresh and can trigger an immediate apply.
        if next_hb is not None and now >= next_hb:
            res = heartbeat_once(server=server, state_dir=state_dir, log_console=True)
            if bool(res.get("policy_changed")):
                next_apply = min(next_apply, time.time())
            next_hb = time.time() + _sleep_with_jitter(heartbeat_interval, jitter)

        now = time.time()

        if now >= next_apply:
            try:
                run_once(server=server, state_dir=state_dir, force=force)
                apply_failures = 0
                next_apply = time.time() + _sleep_with_jitter(apply_interval, jitter)
            except Exception as e:
                apply_failures += 1
                backoff = min(300, 5 * (2 ** min(apply_failures - 1, 5)))
                print(
                    f"[baseliner-agent] run-loop: run_once failed "
                    f"(attempt={apply_failures}, backoff={backoff}s): {e}",
                    file=sys.stderr,
                )
                next_apply = time.time() + backoff

        # Update scheduler metadata for local visibility (health.json, support bundles, etc.)
        st = AgentState.load(state_dir)
        st.apply_interval_seconds = apply_interval
        st.heartbeat_interval_seconds = heartbeat_interval
        st.next_apply_due_at = datetime.fromtimestamp(next_apply, tz=timezone.utc).isoformat()
        if next_hb is not None:
            st.next_heartbeat_due_at = datetime.fromtimestamp(next_hb, tz=timezone.utc).isoformat()
        else:
            st.next_heartbeat_due_at = None

        # Persist state first (so health references stable values), then write health.json.
        st.save(state_dir)
        try:
            write_health(state_dir, state=st)
        except Exception:
            pass

        # Sleep until the next scheduled operation.
        next_due = next_apply
        if next_hb is not None:
            next_due = min(next_due, next_hb)
        next_due = min(next_due, next_cmd)
        sleep_s = max(1, int(next_due - time.time()))
        time.sleep(sleep_s)


def _auto_enroll_if_needed(*, server: str, state_dir: str, cfg) -> None:
    state = AgentState.load(state_dir)
    try:
        existing_token = state.load_device_token(state_dir)
    except Exception:
        existing_token = None
    device_key = state.device_key or socket.gethostname()
    enroll_token = _resolve_enroll_token(
        enroll_token=getattr(cfg, "enroll_token", None),
        bulk_token_id=getattr(cfg, "bulk_token_id", None),
        bulk_secret=getattr(cfg, "bulk_secret", None),
        device_key=device_key,
    )
    if existing_token or not enroll_token:
        return

    tags = getattr(cfg, "tags", {}) or {}

    try:
        enroll_device(
            server=server,
            enroll_token=enroll_token,
            device_key=device_key,
            tags=tags,
            state_dir=state_dir,
            tenant_id=getattr(cfg, "tenant_id", None),
        )
    except Exception as exc:
        print(f"[WARN] Auto-enroll failed: {exc}", file=sys.stderr)


def _parse_tags(s: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not s.strip():
        return out
    parts = [p.strip() for p in s.split(",") if p.strip()]
    for p in parts:
        if "=" not in p:
            out[p] = True
        else:
            k, v = p.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _resolve_enroll_token(
    *,
    enroll_token: str | None,
    bulk_token_id: str | None,
    bulk_secret: str | None,
    device_key: str,
) -> str | None:
    enroll_token = enroll_token.strip() if enroll_token else None
    bulk_token_id = bulk_token_id.strip() if bulk_token_id else None
    bulk_secret = bulk_secret.strip() if bulk_secret else None
    if enroll_token and (bulk_token_id or bulk_secret):
        return None
    if bulk_token_id or bulk_secret:
        if not bulk_token_id or not bulk_secret:
            return None
        return derive_bulk_enroll_token(bulk_token_id, bulk_secret, device_key)
    return enroll_token


def _redact_config_for_print(cfg: Any) -> dict[str, Any]:
    return {
        "server_url": cfg.server_url,
        "enroll_token": "***redacted***" if getattr(cfg, "enroll_token", None) else None,
        "bulk_token_id": getattr(cfg, "bulk_token_id", None),
        "bulk_secret": "***redacted***" if getattr(cfg, "bulk_secret", None) else None,
        "poll_interval_seconds": cfg.poll_interval_seconds,
        "heartbeat_interval_seconds": getattr(cfg, "heartbeat_interval_seconds", 0),
        "command_poll_interval_seconds": getattr(cfg, "command_poll_interval_seconds", 10),
        "command_burst_repoll_limit": getattr(cfg, "command_burst_repoll_limit", 2),
        "command_burst_repoll_delay_seconds": getattr(cfg, "command_burst_repoll_delay_seconds", 1),
        "jitter_seconds": getattr(cfg, "jitter_seconds", 0),
        "log_level": cfg.log_level,
        "tags": cfg.tags or {},
        "state_dir": cfg.state_dir,
        "winget_path": getattr(cfg, "winget_path", None),
        "winget_diagnostics_verbose": getattr(cfg, "winget_diagnostics_verbose", False),
        "winget_bootstrap_mode": getattr(cfg, "winget_bootstrap_mode", "admin_approve"),
        "winget_bootstrap_url": getattr(cfg, "winget_bootstrap_url", None),
        "winget_bootstrap_sha256": getattr(cfg, "winget_bootstrap_sha256", None),
        "winget_bootstrap_local_path": getattr(cfg, "winget_bootstrap_local_path", None),
        "winget_bootstrap_allow_insecure": getattr(cfg, "winget_bootstrap_allow_insecure", False),
        "eventlog_enabled": getattr(cfg, "eventlog_enabled", True),
        "eventlog_level": getattr(cfg, "eventlog_level", "info"),
        "eventlog_heartbeat_enabled": getattr(cfg, "eventlog_heartbeat_enabled", False),
        "eventlog_min_run_summary_interval_seconds": getattr(
            cfg, "eventlog_min_run_summary_interval_seconds", 300
        ),
        "allow_run_library_script_commands": getattr(
            cfg, "allow_run_library_script_commands", False
        ),
        "allowed_server_urls": getattr(cfg, "allowed_server_urls", []),
        "queue_warn_depth": getattr(cfg, "queue_warn_depth", 100),
        "queue_warn_oldest_seconds": getattr(cfg, "queue_warn_oldest_seconds", 7200),
    }


def _warn_if_token_acl_broad(state_dir: str) -> None:
    try:
        from .state import check_device_token_acl

        acl = check_device_token_acl(state_dir)
        if not acl.get("exists") or acl.get("ok", True):
            return

        msg = (
            "device_token.dpapi ACL is broader than expected; token file should be limited "
            "to SYSTEM/Administrators."
        )
        print(f"[WARN] {msg}", file=sys.stderr)
        try:
            from . import windows_eventlog

            windows_eventlog.emit_warning(1602, "Insecure token file ACL detected", acl)
        except Exception:
            pass
    except Exception:
        pass


def _normalize_server_url(url: str) -> str:
    return str(url or "").strip().lower().rstrip("/")


def _assert_server_allowed(server: str, cfg: Any) -> None:
    allowed = getattr(cfg, "allowed_server_urls", None) or []
    if not allowed:
        return
    normalized_server = _normalize_server_url(server)
    allowed_set = {_normalize_server_url(x) for x in allowed if str(x).strip()}
    if normalized_server and normalized_server in allowed_set:
        return
    raise RuntimeError(
        f"server URL '{server}' is not in allowed_server_urls; "
        "update agent.toml or BASELINER_ALLOWED_SERVER_URLS"
    )


def _sleep_with_jitter(base_seconds: int, jitter_seconds: int) -> int:
    base_seconds = max(1, int(base_seconds))
    jitter_seconds = max(0, int(jitter_seconds))
    if jitter_seconds <= 0:
        return base_seconds
    return base_seconds + random.randint(0, jitter_seconds)
