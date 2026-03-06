from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

try:
    import tomllib  # py3.11+
except Exception:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]


@dataclass
class AgentConfig:
    server_url: str | None = None
    enroll_token: str | None = None
    bulk_token_id: str | None = None
    bulk_secret: str | None = None
    tenant_id: str | None = None

    # Scheduling knobs used by `baseliner-agent run-loop`.
    # (CLI flags can override; env vars can override config file.)
    poll_interval_seconds: int = 900
    heartbeat_interval_seconds: int = 0
    drift_sweep_interval_seconds: int = 86400
    # How often to poll the server command queue.
    command_poll_interval_seconds: int = 10
    command_burst_repoll_limit: int = 2
    command_burst_repoll_delay_seconds: int = 1
    jitter_seconds: int = 0

    log_level: str = "info"
    tags: dict[str, Any] = field(default_factory=dict)
    state_dir: str | None = None
    winget_path: str | None = None
    winget_diagnostics_verbose: bool = False
    winget_bootstrap_mode: str = "admin_approve"
    winget_bootstrap_url: str | None = None
    winget_bootstrap_sha256: str | None = None
    winget_bootstrap_local_path: str | None = None
    winget_bootstrap_allow_insecure: bool = False

    # Event Log settings (Windows)
    eventlog_enabled: bool = True
    eventlog_level: str = "info"
    eventlog_heartbeat_enabled: bool = False
    eventlog_min_run_summary_interval_seconds: int = 300
    allow_run_library_script_commands: bool = False
    allowed_server_urls: list[str] = field(default_factory=list)
    queue_warn_depth: int = 100
    queue_warn_oldest_seconds: int = 7200


def default_config_path() -> Path:
    programdata = os.environ.get("ProgramData") or r"C:\ProgramData"
    return Path(programdata) / "Baseliner" / "agent.toml"


def _parse_tags_str(s: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    s = (s or "").strip()
    if not s:
        return out
    parts = [p.strip() for p in s.split(",") if p.strip()]
    for p in parts:
        if "=" not in p:
            out[p] = True
        else:
            k, v = p.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _parse_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in {"1", "true", "yes", "y", "on"}:
        return True
    if s in {"0", "false", "no", "n", "off"}:
        return False
    return None


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    if tomllib is None:
        raise RuntimeError("tomllib not available; use Python 3.11+ or switch config format.")

    # IMPORTANT: tolerate UTF-8 BOM (common when edited in some Windows tools)
    text = path.read_text(encoding="utf-8-sig")

    data = tomllib.loads(text)
    if not isinstance(data, dict):
        return {}
    return data


def _parse_str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        out: list[str] = []
        for it in value:
            s = str(it).strip()
            if s:
                out.append(s)
        return out
    if isinstance(value, str):
        return [p.strip() for p in value.split(",") if p.strip()]
    return []


def load_config(
    config_path: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> AgentConfig:
    """
    Precedence (lowest -> highest):
      defaults -> config file -> environment variables

    CLI overrides should be applied by caller after this returns.
    """
    env = env or os.environ
    path = config_path or default_config_path()

    raw = _read_toml(path)

    # Support either top-level keys or a [agent] table
    agent = raw.get("agent")
    if isinstance(agent, dict):
        raw = agent

    cfg = AgentConfig()

    # File values
    if isinstance(raw.get("server_url"), str):
        cfg.server_url = raw["server_url"]
    if isinstance(raw.get("enroll_token"), str):
        cfg.enroll_token = raw["enroll_token"]
    if isinstance(raw.get("bulk_token_id"), str):
        cfg.bulk_token_id = raw["bulk_token_id"]
    if isinstance(raw.get("bulk_secret"), str):
        cfg.bulk_secret = raw["bulk_secret"]
    if isinstance(raw.get("tenant_id"), str):
        cfg.tenant_id = raw["tenant_id"]
    if isinstance(raw.get("poll_interval_seconds"), int):
        cfg.poll_interval_seconds = raw["poll_interval_seconds"]
    if isinstance(raw.get("heartbeat_interval_seconds"), int):
        cfg.heartbeat_interval_seconds = raw["heartbeat_interval_seconds"]
    if isinstance(raw.get("drift_sweep_interval_seconds"), int):
        cfg.drift_sweep_interval_seconds = raw["drift_sweep_interval_seconds"]
    if isinstance(raw.get("command_poll_interval_seconds"), int):
        cfg.command_poll_interval_seconds = raw["command_poll_interval_seconds"]
    if isinstance(raw.get("command_burst_repoll_limit"), int):
        cfg.command_burst_repoll_limit = max(0, int(raw["command_burst_repoll_limit"]))
    if isinstance(raw.get("command_burst_repoll_delay_seconds"), int):
        cfg.command_burst_repoll_delay_seconds = max(
            0, int(raw["command_burst_repoll_delay_seconds"])
        )
    if isinstance(raw.get("jitter_seconds"), int):
        cfg.jitter_seconds = raw["jitter_seconds"]
    if isinstance(raw.get("log_level"), str):
        cfg.log_level = raw["log_level"]
    if isinstance(raw.get("state_dir"), str):
        cfg.state_dir = raw["state_dir"]
    if isinstance(raw.get("winget_path"), str):
        cfg.winget_path = raw["winget_path"]
    if _parse_bool(raw.get("winget_diagnostics_verbose")) is True:
        cfg.winget_diagnostics_verbose = True
    if isinstance(raw.get("winget_bootstrap_mode"), str):
        cfg.winget_bootstrap_mode = raw["winget_bootstrap_mode"]
    if isinstance(raw.get("winget_bootstrap_url"), str):
        cfg.winget_bootstrap_url = raw["winget_bootstrap_url"]
    if isinstance(raw.get("winget_bootstrap_sha256"), str):
        cfg.winget_bootstrap_sha256 = raw["winget_bootstrap_sha256"]
    if isinstance(raw.get("winget_bootstrap_local_path"), str):
        cfg.winget_bootstrap_local_path = raw["winget_bootstrap_local_path"]
    if _parse_bool(raw.get("winget_bootstrap_allow_insecure")) is True:
        cfg.winget_bootstrap_allow_insecure = True

    # EventLog settings
    if _parse_bool(raw.get("eventlog_enabled")) is False:
        cfg.eventlog_enabled = False
    if isinstance(raw.get("eventlog_level"), str):
        cfg.eventlog_level = raw["eventlog_level"]
    if _parse_bool(raw.get("eventlog_heartbeat_enabled")) is True:
        cfg.eventlog_heartbeat_enabled = True
    if isinstance(raw.get("eventlog_min_run_summary_interval_seconds"), int):
        cfg.eventlog_min_run_summary_interval_seconds = raw[
            "eventlog_min_run_summary_interval_seconds"
        ]
    parsed_allow_run_library_script = _parse_bool(raw.get("allow_run_library_script_commands"))
    if parsed_allow_run_library_script is not None:
        cfg.allow_run_library_script_commands = parsed_allow_run_library_script
    parsed_allowed_servers = _parse_str_list(raw.get("allowed_server_urls"))
    if parsed_allowed_servers:
        cfg.allowed_server_urls = parsed_allowed_servers
    if isinstance(raw.get("queue_warn_depth"), int):
        cfg.queue_warn_depth = max(0, int(raw["queue_warn_depth"]))
    if isinstance(raw.get("queue_warn_oldest_seconds"), int):
        cfg.queue_warn_oldest_seconds = max(0, int(raw["queue_warn_oldest_seconds"]))

    tags_val = raw.get("tags")
    if isinstance(tags_val, dict):
        cfg.tags = dict(tags_val)
    elif isinstance(tags_val, list):
        cfg.tags = {str(tag): True for tag in tags_val}

    # Env overrides (tolerant; ignore bad values rather than crash)
    if env.get("BASELINER_SERVER_URL"):
        cfg.server_url = env["BASELINER_SERVER_URL"].strip() or cfg.server_url

    if env.get("BASELINER_ENROLL_TOKEN"):
        cfg.enroll_token = env["BASELINER_ENROLL_TOKEN"].strip() or cfg.enroll_token

    if env.get("BASELINER_BULK_TOKEN_ID"):
        cfg.bulk_token_id = env["BASELINER_BULK_TOKEN_ID"].strip() or cfg.bulk_token_id

    if env.get("BASELINER_BULK_SECRET"):
        cfg.bulk_secret = env["BASELINER_BULK_SECRET"].strip() or cfg.bulk_secret

    if env.get("BASELINER_TENANT_ID"):
        cfg.tenant_id = env["BASELINER_TENANT_ID"].strip() or cfg.tenant_id

    if env.get("BASELINER_POLL_INTERVAL_SECONDS"):
        try:
            cfg.poll_interval_seconds = int(env["BASELINER_POLL_INTERVAL_SECONDS"])
        except Exception:
            pass

    if env.get("BASELINER_HEARTBEAT_INTERVAL_SECONDS"):
        try:
            cfg.heartbeat_interval_seconds = int(env["BASELINER_HEARTBEAT_INTERVAL_SECONDS"])
        except Exception:
            pass
    if env.get("BASELINER_DRIFT_SWEEP_INTERVAL_SECONDS"):
        try:
            cfg.drift_sweep_interval_seconds = int(env["BASELINER_DRIFT_SWEEP_INTERVAL_SECONDS"])
        except Exception:
            pass

    if env.get("BASELINER_COMMAND_POLL_INTERVAL_SECONDS"):
        try:
            cfg.command_poll_interval_seconds = int(env["BASELINER_COMMAND_POLL_INTERVAL_SECONDS"])
        except Exception:
            pass
    if env.get("BASELINER_COMMAND_BURST_REPOLL_LIMIT"):
        try:
            cfg.command_burst_repoll_limit = max(
                0, int(env["BASELINER_COMMAND_BURST_REPOLL_LIMIT"])
            )
        except Exception:
            pass
    if env.get("BASELINER_COMMAND_BURST_REPOLL_DELAY_SECONDS"):
        try:
            cfg.command_burst_repoll_delay_seconds = max(
                0, int(env["BASELINER_COMMAND_BURST_REPOLL_DELAY_SECONDS"])
            )
        except Exception:
            pass

    if env.get("BASELINER_JITTER_SECONDS"):
        try:
            cfg.jitter_seconds = int(env["BASELINER_JITTER_SECONDS"])
        except Exception:
            pass

    if env.get("BASELINER_LOG_LEVEL"):
        cfg.log_level = env["BASELINER_LOG_LEVEL"].strip() or cfg.log_level

    if env.get("BASELINER_STATE_DIR"):
        cfg.state_dir = env["BASELINER_STATE_DIR"].strip() or cfg.state_dir

    if env.get("BASELINER_TAGS"):
        env_tags = _parse_tags_str(env["BASELINER_TAGS"])
        if env_tags:
            merged = dict(cfg.tags)
            merged.update(env_tags)
            cfg.tags = merged

    if env.get("BASELINER_WINGET_PATH"):
        cfg.winget_path = env["BASELINER_WINGET_PATH"].strip() or cfg.winget_path
    if env.get("BASELINER_WINGET_DIAGNOSTICS_VERBOSE"):
        parsed = _parse_bool(env.get("BASELINER_WINGET_DIAGNOSTICS_VERBOSE"))
        if parsed is not None:
            cfg.winget_diagnostics_verbose = parsed
    if env.get("BASELINER_WINGET_BOOTSTRAP_MODE"):
        cfg.winget_bootstrap_mode = env["BASELINER_WINGET_BOOTSTRAP_MODE"].strip()
    if env.get("BASELINER_WINGET_BOOTSTRAP_URL"):
        cfg.winget_bootstrap_url = env["BASELINER_WINGET_BOOTSTRAP_URL"].strip()
    if env.get("BASELINER_WINGET_BOOTSTRAP_SHA256"):
        cfg.winget_bootstrap_sha256 = env["BASELINER_WINGET_BOOTSTRAP_SHA256"].strip()
    if env.get("BASELINER_WINGET_BOOTSTRAP_LOCAL_PATH"):
        cfg.winget_bootstrap_local_path = env["BASELINER_WINGET_BOOTSTRAP_LOCAL_PATH"].strip()
    if env.get("BASELINER_WINGET_BOOTSTRAP_ALLOW_INSECURE"):
        parsed = _parse_bool(env.get("BASELINER_WINGET_BOOTSTRAP_ALLOW_INSECURE"))
        if parsed is not None:
            cfg.winget_bootstrap_allow_insecure = parsed

    # EventLog env overrides
    if env.get("BASELINER_EVENTLOG_ENABLED"):
        parsed = _parse_bool(env.get("BASELINER_EVENTLOG_ENABLED"))
        if parsed is not None:
            cfg.eventlog_enabled = parsed
    if env.get("BASELINER_EVENTLOG_LEVEL"):
        cfg.eventlog_level = env["BASELINER_EVENTLOG_LEVEL"].strip() or cfg.eventlog_level
    if env.get("BASELINER_EVENTLOG_HEARTBEAT_ENABLED"):
        parsed = _parse_bool(env.get("BASELINER_EVENTLOG_HEARTBEAT_ENABLED"))
        if parsed is not None:
            cfg.eventlog_heartbeat_enabled = parsed
    if env.get("BASELINER_EVENTLOG_MIN_RUN_SUMMARY_INTERVAL_SECONDS"):
        try:
            cfg.eventlog_min_run_summary_interval_seconds = int(
                env["BASELINER_EVENTLOG_MIN_RUN_SUMMARY_INTERVAL_SECONDS"]
            )
        except Exception:
            pass

    if env.get("BASELINER_ALLOW_RUN_LIBRARY_SCRIPT_COMMANDS"):
        parsed = _parse_bool(env.get("BASELINER_ALLOW_RUN_LIBRARY_SCRIPT_COMMANDS"))
        if parsed is not None:
            cfg.allow_run_library_script_commands = parsed
    if env.get("BASELINER_ALLOWED_SERVER_URLS"):
        parsed_servers = _parse_str_list(env.get("BASELINER_ALLOWED_SERVER_URLS"))
        if parsed_servers:
            cfg.allowed_server_urls = parsed_servers
    if env.get("BASELINER_QUEUE_WARN_DEPTH"):
        try:
            cfg.queue_warn_depth = max(0, int(env["BASELINER_QUEUE_WARN_DEPTH"]))
        except Exception:
            pass
    if env.get("BASELINER_QUEUE_WARN_OLDEST_SECONDS"):
        try:
            cfg.queue_warn_oldest_seconds = max(0, int(env["BASELINER_QUEUE_WARN_OLDEST_SECONDS"]))
        except Exception:
            pass

    return cfg


def merge_tags(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base or {})
    merged.update(override or {})
    return merged
