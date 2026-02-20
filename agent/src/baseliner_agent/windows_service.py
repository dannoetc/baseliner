import logging
import os
import subprocess
import sys
import threading
import time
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


SERVICE_NAME = "BaselinerAgent"
SERVICE_DISPLAY = "Baseliner Agent"
SERVICE_DESC = "Baseliner device agent (Python)."
RUN_LOOP_LOG_MAX_BYTES = 10 * 1024 * 1024
RUN_LOOP_LOG_BACKUP_COUNT = 5
CHILD_RESTART_MAX_BACKOFF_SECONDS = 300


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


class BaselinerService(win32serviceutil.ServiceFramework):
    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = SERVICE_DISPLAY
    _svc_description_ = SERVICE_DESC

    def __init__(self, args):
        super().__init__(args)
        self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
        self.proc = None
        self.child_log = None
        self.child_output_thread: threading.Thread | None = None
        logpath = _ensure_log_dir()
        self.logger = _setup_logger(logpath)
        self.run_loop_logger = _setup_run_loop_logger(_run_loop_log_path())

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        self.logger.info("Service stop requested")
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
            # Default config/state paths are handled by the child run-loop; we just ask it to run-loop.
            cmd = [exe]
            config_override = os.environ.get("BASELINER_CONFIG", "").strip()
            state_override = os.environ.get("BASELINER_STATE_DIR", "").strip()
            if config_override:
                cmd += ["--config", config_override]
            if state_override:
                cmd += ["--state-dir", state_override]
            cmd.append("run-loop")
            # If the binary supports --service to run as service and handoff, avoid recursion.
            # We explicitly spawn run-loop to keep stop semantics simple.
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

                # Child crashed: restart with bounded exponential backoff.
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
                            },
                        )
                    except Exception:
                        pass
                rc = win32event.WaitForSingleObject(self.hWaitStop, int(backoff_s * 1000))
                if rc == win32event.WAIT_OBJECT_0:
                    self.logger.info("Stop requested during restart backoff")
                    break
        except Exception as e:
            try:
                self.logger.exception("Service exception: %s", e)
            except Exception:
                pass
        finally:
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
