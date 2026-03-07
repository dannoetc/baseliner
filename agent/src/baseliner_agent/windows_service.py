import logging
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

try:
    import servicemanager
    import win32event
    import win32service
    import win32serviceutil
except Exception:  # pragma: no cover - only on Windows
    win32event = win32service = win32serviceutil = servicemanager = None

try:
    from . import windows_eventlog
except Exception:
    windows_eventlog = None  # type: ignore[assignment]

try:
    from .tray_session import launch_tray_for_active_user_session
except Exception:
    launch_tray_for_active_user_session = None  # type: ignore[assignment]

_ServiceFrameworkBase = win32serviceutil.ServiceFramework if win32serviceutil else object


SERVICE_NAME = "BaselinerAgent"
SERVICE_DISPLAY = "Baseliner Agent"
SERVICE_DESC = "Baseliner device agent (Python)."
RUN_LOOP_LOG_MAX_BYTES = 10 * 1024 * 1024
RUN_LOOP_LOG_BACKUP_COUNT = 5
CHILD_RESTART_MAX_BACKOFF_SECONDS = 300
BROKER_LOG_MAX_BYTES = 2 * 1024 * 1024
SERVICE_RUN_MODE_ENV = "BASELINER_SERVICE_RUN_MODE"
SERVICE_RUN_MODE_INPROC = "inproc"
SERVICE_RUN_MODE_CHILDPROC = "childproc"
LOOP_STALL_SECONDS_ENV = "BASELINER_LOOP_STALL_SECONDS"
LOOP_STALL_SECONDS_DEFAULT = 180
LOOP_RESTART_MAX_PER_HOUR_ENV = "BASELINER_LOOP_RESTART_MAX_PER_HOUR"
LOOP_RESTART_MAX_PER_HOUR_DEFAULT = 6
LOOP_RESTART_COOLDOWN_SECONDS_ENV = "BASELINER_LOOP_RESTART_COOLDOWN_SECONDS"
LOOP_RESTART_COOLDOWN_SECONDS_DEFAULT = 900


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _env_int(name: str, default: int, *, min_value: int, max_value: int) -> int:
    raw = str(os.environ.get(name, "") or "").strip()
    if not raw:
        return default
    try:
        parsed = int(raw)
    except Exception:
        return default
    if parsed < min_value:
        return min_value
    if parsed > max_value:
        return max_value
    return parsed


def _service_run_mode_from_env(env: dict[str, str] | None = None) -> str:
    source = env if env is not None else os.environ
    raw = str(source.get(SERVICE_RUN_MODE_ENV, "") or "").strip().lower()
    if raw in {SERVICE_RUN_MODE_CHILDPROC, "child", "legacy"}:
        return SERVICE_RUN_MODE_CHILDPROC
    return SERVICE_RUN_MODE_INPROC


def _ensure_log_dir():
    programdata = os.environ.get("ProgramData", r"C:\ProgramData")
    logs = os.path.join(programdata, "Baseliner", "logs")
    os.makedirs(logs, exist_ok=True)
    return os.path.join(logs, "service.log")


def _setup_logger(path: str):
    logger = logging.getLogger("baseliner.service")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    return logger


def _run_loop_log_path() -> str:
    programdata = os.environ.get("ProgramData", r"C:\ProgramData")
    return os.path.join(programdata, "Baseliner", "logs", "run-loop.log")


def _setup_run_loop_logger(path: str) -> logging.Logger:
    logger = logging.getLogger("baseliner.service.run_loop")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handler = RotatingFileHandler(
            path,
            maxBytes=RUN_LOOP_LOG_MAX_BYTES,
            backupCount=RUN_LOOP_LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        fmt = logging.Formatter("%(asctime)s %(message)s")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    return logger


def _broker_log_path() -> str:
    programdata = os.environ.get("ProgramData", r"C:\ProgramData")
    return os.path.join(programdata, "Baseliner", "logs", "broker.log")


def _setup_broker_logger(path: str) -> logging.Logger:
    logger = logging.getLogger("baseliner.service.ui_broker")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handler = RotatingFileHandler(
            path,
            maxBytes=BROKER_LOG_MAX_BYTES,
            backupCount=3,
            encoding="utf-8",
        )
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    return logger


def _pump_child_output(stream, logger: logging.Logger) -> None:
    try:
        if stream is None:
            return
        while True:
            line = stream.readline()
            if line == "":
                break
            logger.info(line.rstrip("\r\n"))
    except Exception:
        pass
    finally:
        try:
            if stream is not None:
                stream.close()
        except Exception:
            pass


def _tray_launch_enabled_from_env(env: dict[str, str] | None = None) -> bool:
    source = env if env is not None else os.environ
    raw = str(source.get("BASELINER_TRAY_LAUNCH_MODE", "") or "").strip().lower()
    return raw in {"1", "true", "yes", "service"}


def _maybe_launch_tray_companion(
    *,
    exe_path: str,
    config_override: str,
    state_override: str,
    logger: logging.Logger,
) -> None:
    if launch_tray_for_active_user_session is None:
        logger.info("Tray companion launch unavailable (missing Windows session APIs)")
        return
    try:
        from .ui_broker import UI_BROKER_PIPE_NAME

        launched = bool(
            launch_tray_for_active_user_session(
                exe_path=exe_path,
                config_path=(config_override or None),
                state_dir=(state_override or None),
                pipe_name=UI_BROKER_PIPE_NAME,
                logger=logger,
            )
        )
        if launched:
            logger.info("Launched tray companion for active user session")
        else:
            logger.info("Tray companion not launched (no interactive session or launch failed)")
    except Exception as exc:
        logger.warning("Tray companion launch failed: %s", exc)


class BaselinerService(_ServiceFrameworkBase):  # type: ignore[misc,valid-type]
    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = SERVICE_DISPLAY
    _svc_description_ = SERVICE_DESC

    def __init__(self, args):
        super().__init__(args)
        self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
        self.proc = None
        self.child_log = None
        self.child_output_thread: threading.Thread | None = None
        self.run_loop_thread: threading.Thread | None = None
        self.run_loop_stop_event = threading.Event()
        self.run_loop_last_tick_at: str | None = None
        self.run_loop_exception_count_rolling = 0
        self.run_loop_restart_timestamps: list[float] = []
        self.run_loop_degraded_until_ts: float | None = None
        self.run_loop_backoff_seconds_current: int | None = None
        self.service_run_mode = _service_run_mode_from_env()
        self.ui_broker = None
        logpath = _ensure_log_dir()
        self.logger = _setup_logger(logpath)
        self.run_loop_logger = _setup_run_loop_logger(_run_loop_log_path())
        self.broker_logger = _setup_broker_logger(_broker_log_path())

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        self.logger.info("Service stop requested")
        self.run_loop_stop_event.set()
        try:
            if self.ui_broker is not None:
                self.ui_broker.stop(timeout_s=5.0)
                self.ui_broker = None
        except Exception:
            pass
        try:
            if self.proc and self.proc.poll() is None:
                self.logger.info("Terminating child process (run-loop)")
                try:
                    self.proc.terminate()
                except Exception:
                    try:
                        self.proc.kill()
                    except Exception:
                        pass
        except Exception:
            pass
        win32event.SetEvent(self.hWaitStop)

    def _service_runtime_state_update(
        self,
        *,
        state_dir: str,
        run_loop_thread_alive: bool,
        degraded_mode: bool,
    ) -> None:
        try:
            from .agent_health import write_health
            from .state import AgentState

            st = AgentState.load(state_dir)
            st.service_runtime_mode = self.service_run_mode
            st.service_run_loop_thread_alive = bool(run_loop_thread_alive)
            st.service_last_loop_tick_at = self.run_loop_last_tick_at
            st.service_loop_exception_count_rolling = int(self.run_loop_exception_count_rolling)
            st.service_restart_backoff_seconds_current = self.run_loop_backoff_seconds_current
            st.service_degraded_mode = bool(degraded_mode)
            st.save(state_dir)
            try:
                write_health(state_dir, state=st)
            except Exception:
                pass
        except Exception:
            pass

    def _record_loop_tick(self, payload: dict[str, object] | None = None) -> None:
        _ = payload
        self.run_loop_last_tick_at = _utcnow_iso()

    def _run_inproc_loop(self, *, server: str, state_dir: str, cfg) -> None:
        from . import cli as cli_module

        cli_module._run_loop(
            server=server,
            state_dir=state_dir,
            apply_interval=int(getattr(cfg, "poll_interval_seconds", 900)),
            heartbeat_interval=int(getattr(cfg, "heartbeat_interval_seconds", 0)),
            drift_sweep_interval=int(getattr(cfg, "drift_sweep_interval_seconds", 86400)),
            command_poll_interval=int(getattr(cfg, "command_poll_interval_seconds", 10)),
            command_burst_repoll_limit=int(getattr(cfg, "command_burst_repoll_limit", 2)),
            command_burst_repoll_delay_seconds=int(
                getattr(cfg, "command_burst_repoll_delay_seconds", 1)
            ),
            stop_event=self.run_loop_stop_event,
            on_tick=self._record_loop_tick,
            jitter=int(getattr(cfg, "jitter_seconds", 0)),
            force=False,
            allow_run_library_script_commands=bool(
                getattr(cfg, "allow_run_library_script_commands", False)
            ),
        )

    def _run_childproc_loop(self, *, exe: str, config_override: str, state_override: str) -> None:
        cmd = [exe]
        if config_override:
            cmd += ["--config", config_override]
        if state_override:
            cmd += ["--state-dir", state_override]
        cmd.append("run-loop")
        self.logger.info("Service child command: %s", " ".join(cmd))
        child_env = os.environ.copy()
        child_env.pop("BASELINER_RUN_AS_SERVICE", None)
        restart_attempt = 0

        while True:
            self.logger.info("Spawning child run-loop process")
            self.proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=child_env,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            self.child_output_thread = threading.Thread(
                target=_pump_child_output,
                args=(self.proc.stdout, self.run_loop_logger),
                daemon=True,
            )
            self.child_output_thread.start()
            child_started_at = time.time()

            stop_requested = False
            while True:
                rc = win32event.WaitForSingleObject(self.hWaitStop, 1000)
                if rc == win32event.WAIT_OBJECT_0:
                    stop_requested = True
                    self.logger.info("Stop event set; terminating child if running")
                    if self.proc and self.proc.poll() is None:
                        try:
                            self.proc.terminate()
                            self.proc.wait(timeout=10)
                        except Exception:
                            try:
                                self.proc.kill()
                            except Exception:
                                pass
                    break

                if self.proc and self.proc.poll() is not None:
                    self.logger.warning(
                        "Child process exited unexpectedly with code %s",
                        str(self.proc.returncode),
                    )
                    break

            if self.child_output_thread is not None:
                try:
                    self.child_output_thread.join(timeout=5)
                except Exception:
                    pass
                self.child_output_thread = None

            if stop_requested:
                break

            uptime_s = max(0, int(time.time() - child_started_at))
            if uptime_s >= 60:
                restart_attempt = 0
            else:
                restart_attempt += 1
            backoff_s = min(
                CHILD_RESTART_MAX_BACKOFF_SECONDS,
                5 * (2 ** min(max(restart_attempt - 1, 0), 5)),
            )
            self.logger.warning(
                "Restarting child in %ss (attempt=%s, uptime=%ss)",
                backoff_s,
                restart_attempt,
                uptime_s,
            )
            if windows_eventlog:
                try:
                    windows_eventlog.emit_warning(
                        1002,
                        "Agent run-loop process crashed; scheduling restart",
                        {
                            "exit_code": self.proc.returncode if self.proc else None,
                            "backoff_seconds": backoff_s,
                            "attempt": restart_attempt,
                            "uptime_seconds": uptime_s,
                            "mode": self.service_run_mode,
                        },
                    )
                except Exception:
                    pass
            rc = win32event.WaitForSingleObject(self.hWaitStop, int(backoff_s * 1000))
            if rc == win32event.WAIT_OBJECT_0:
                self.logger.info("Stop requested during restart backoff")
                break

    def SvcDoRun(self):
        self.logger.info("Service starting")
        if windows_eventlog:
            try:
                from .state import get_installed_agent_version

                version = get_installed_agent_version() or "unknown"
                windows_eventlog.emit_info(1000, "Agent service started", {"version": version})
            except Exception:
                pass
        try:
            # Determine exe to spawn. When packaged, sys.executable points to the exe.
            exe = sys.executable
            config_override = os.environ.get("BASELINER_CONFIG", "").strip()
            state_override = os.environ.get("BASELINER_STATE_DIR", "").strip()

            # Start UI broker (read-only named-pipe interface for user-mode UI stubs).
            try:
                from .config import default_config_path
                from .state import default_state_dir
                from .ui_broker import UiBrokerServer

                broker_config = config_override or str(default_config_path())
                broker_state = state_override or str(default_state_dir())
                self.ui_broker = UiBrokerServer(
                    state_dir=broker_state,
                    config_path=broker_config,
                    logger=self.broker_logger,
                )
                self.ui_broker.start()
            except Exception as e:
                self.broker_logger.warning("UI broker failed to start: %s", e)

            # Optional: launch tray directly from service when explicitly enabled.
            if _tray_launch_enabled_from_env():
                _maybe_launch_tray_companion(
                    exe_path=exe,
                    config_override=config_override,
                    state_override=state_override,
                    logger=self.logger,
                )
            else:
                self.logger.info(
                    "Tray launch mode disabled in service; relying on user-session startup"
                )
            from .config import default_config_path, load_config
            from .state import default_state_dir

            cfg_path = default_config_path()
            if config_override:
                cfg_path = type(cfg_path)(config_override)
            cfg = load_config(cfg_path)
            state_dir = str(default_state_dir())
            if cfg.state_dir:
                state_dir = str(cfg.state_dir)
            if state_override:
                state_dir = state_override

            stall_seconds = _env_int(
                LOOP_STALL_SECONDS_ENV,
                LOOP_STALL_SECONDS_DEFAULT,
                min_value=30,
                max_value=3600,
            )
            max_restarts_per_hour = _env_int(
                LOOP_RESTART_MAX_PER_HOUR_ENV,
                LOOP_RESTART_MAX_PER_HOUR_DEFAULT,
                min_value=1,
                max_value=100,
            )
            restart_cooldown_s = _env_int(
                LOOP_RESTART_COOLDOWN_SECONDS_ENV,
                LOOP_RESTART_COOLDOWN_SECONDS_DEFAULT,
                min_value=30,
                max_value=86400,
            )

            self.logger.info("Service run mode: %s", self.service_run_mode)
            self.logger.info(
                "Service watchdog config: stall=%ss max_restarts_per_hour=%s cooldown=%ss",
                stall_seconds,
                max_restarts_per_hour,
                restart_cooldown_s,
            )

            if windows_eventlog:
                try:
                    windows_eventlog.emit_info(
                        1003,
                        "Agent service runtime mode selected",
                        {"mode": self.service_run_mode},
                    )
                except Exception:
                    pass

            if self.service_run_mode == SERVICE_RUN_MODE_CHILDPROC:
                self._run_childproc_loop(
                    exe=exe,
                    config_override=config_override,
                    state_override=state_override,
                )
            else:
                if not cfg.server_url:
                    raise RuntimeError(
                        "server_url is required for in-process run-loop mode; configure agent.toml"
                    )

                restart_attempt = 0
                while True:
                    if (
                        win32event.WaitForSingleObject(self.hWaitStop, 0)
                        == win32event.WAIT_OBJECT_0
                    ):
                        break

                    now_ts = time.time()
                    if (
                        self.run_loop_degraded_until_ts is not None
                        and now_ts < self.run_loop_degraded_until_ts
                    ):
                        self.run_loop_backoff_seconds_current = int(
                            self.run_loop_degraded_until_ts - now_ts
                        )
                        self._service_runtime_state_update(
                            state_dir=state_dir,
                            run_loop_thread_alive=False,
                            degraded_mode=True,
                        )
                        time.sleep(min(5, max(1, self.run_loop_backoff_seconds_current)))
                        continue
                    self.run_loop_degraded_until_ts = None
                    self.run_loop_backoff_seconds_current = None
                    self.run_loop_stop_event.clear()
                    self.run_loop_last_tick_at = _utcnow_iso()
                    self.run_loop_thread = threading.Thread(
                        target=self._run_inproc_loop,
                        kwargs={"server": str(cfg.server_url), "state_dir": state_dir, "cfg": cfg},
                        daemon=True,
                        name="baseliner-run-loop",
                    )
                    self.run_loop_thread.start()
                    self._service_runtime_state_update(
                        state_dir=state_dir,
                        run_loop_thread_alive=True,
                        degraded_mode=False,
                    )

                    stop_requested = False
                    restart_reason = "loop_exited"
                    while self.run_loop_thread.is_alive():
                        rc = win32event.WaitForSingleObject(self.hWaitStop, 1000)
                        if rc == win32event.WAIT_OBJECT_0:
                            stop_requested = True
                            self.run_loop_stop_event.set()
                            break

                        if self.run_loop_last_tick_at:
                            try:
                                last_tick = datetime.fromisoformat(
                                    self.run_loop_last_tick_at.replace("Z", "+00:00")
                                )
                                age_s = max(
                                    0,
                                    int((datetime.now(timezone.utc) - last_tick).total_seconds()),
                                )
                                if age_s > stall_seconds:
                                    restart_reason = "watchdog_stall"
                                    self.logger.warning(
                                        "Run-loop watchdog stall detected (age=%ss, threshold=%ss)",
                                        age_s,
                                        stall_seconds,
                                    )
                                    self.run_loop_stop_event.set()
                                    break
                            except Exception:
                                pass

                    if self.run_loop_thread is not None:
                        self.run_loop_thread.join(timeout=10)
                    self._service_runtime_state_update(
                        state_dir=state_dir,
                        run_loop_thread_alive=False,
                        degraded_mode=False,
                    )
                    self.run_loop_thread = None

                    if stop_requested:
                        break

                    self.run_loop_exception_count_rolling += 1
                    restart_attempt += 1
                    now = time.time()
                    self.run_loop_restart_timestamps = [
                        ts for ts in self.run_loop_restart_timestamps if (now - ts) <= 3600
                    ]
                    self.run_loop_restart_timestamps.append(now)
                    if len(self.run_loop_restart_timestamps) > max_restarts_per_hour:
                        self.run_loop_degraded_until_ts = now + restart_cooldown_s
                        self.logger.error(
                            "Run-loop restart storm detected (%s/%s in last hour); entering cooldown for %ss",
                            len(self.run_loop_restart_timestamps),
                            max_restarts_per_hour,
                            restart_cooldown_s,
                        )
                        if windows_eventlog:
                            try:
                                windows_eventlog.emit_warning(
                                    1004,
                                    "Run-loop restart storm detected; entering degraded cooldown",
                                    {
                                        "restarts_last_hour": len(self.run_loop_restart_timestamps),
                                        "max_restarts_per_hour": max_restarts_per_hour,
                                        "cooldown_seconds": restart_cooldown_s,
                                        "reason": restart_reason,
                                    },
                                )
                            except Exception:
                                pass
                        continue

                    backoff_s = min(
                        CHILD_RESTART_MAX_BACKOFF_SECONDS,
                        5 * (2 ** min(max(restart_attempt - 1, 0), 5)),
                    )
                    self.run_loop_backoff_seconds_current = backoff_s
                    self._service_runtime_state_update(
                        state_dir=state_dir,
                        run_loop_thread_alive=False,
                        degraded_mode=False,
                    )
                    self.logger.warning(
                        "Restarting in-process run-loop in %ss (attempt=%s, reason=%s)",
                        backoff_s,
                        restart_attempt,
                        restart_reason,
                    )
                    if windows_eventlog:
                        try:
                            windows_eventlog.emit_warning(
                                1005,
                                "In-process run-loop restarting with backoff",
                                {
                                    "attempt": restart_attempt,
                                    "backoff_seconds": backoff_s,
                                    "reason": restart_reason,
                                },
                            )
                        except Exception:
                            pass
                    if (
                        win32event.WaitForSingleObject(self.hWaitStop, int(backoff_s * 1000))
                        == win32event.WAIT_OBJECT_0
                    ):
                        break
        except Exception as e:
            try:
                self.logger.exception("Service exception: %s", e)
            except Exception:
                pass
        finally:
            try:
                if self.ui_broker is not None:
                    self.ui_broker.stop(timeout_s=3.0)
                    self.ui_broker = None
            except Exception:
                pass
            try:
                if self.child_output_thread is not None:
                    self.child_output_thread.join(timeout=2)
            except Exception:
                pass
            self.logger.info("Service stopped")
            if windows_eventlog:
                try:
                    windows_eventlog.emit_info(1001, "Agent service stopped")
                except Exception:
                    pass


def run_service():
    if win32serviceutil is None:
        raise RuntimeError("pywin32 is required to run the Windows service")

    # Remove --service flag from sys.argv if present (it may be in ImagePath).
    # The Service Manager will call us via binPath (which includes "--service"),
    # so we need to strip it before calling HandleCommandLine() which expects
    # only the exe name or service commands (install, start, stop, etc.)
    cleaned_argv = [arg for arg in sys.argv if arg != "--service"]
    if not cleaned_argv:
        cleaned_argv = [sys.argv[0]]

    sys.argv = cleaned_argv
    service_commands = {"install", "remove", "update", "start", "stop", "restart", "debug"}
    if any(arg in service_commands for arg in sys.argv[1:]):
        return win32serviceutil.HandleCommandLine(BaselinerService)

    if servicemanager is None:
        raise RuntimeError("pywin32 servicemanager is required to run the Windows service")

    servicemanager.Initialize()
    servicemanager.PrepareToHostSingle(BaselinerService)
    servicemanager.StartServiceCtrlDispatcher()
