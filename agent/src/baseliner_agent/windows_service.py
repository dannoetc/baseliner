import os
import subprocess
import sys
import logging
from logging.handlers import RotatingFileHandler

try:
    import win32event
    import win32service
    import win32serviceutil
except Exception:  # pragma: no cover - only on Windows
    win32event = win32service = win32serviceutil = None


SERVICE_NAME = "BaselinerAgent"
SERVICE_DISPLAY = "Baseliner Agent"
SERVICE_DESC = "Baseliner device agent (Python)."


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


class BaselinerService(win32serviceutil.ServiceFramework):
    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = SERVICE_DISPLAY
    _svc_description_ = SERVICE_DESC

    def __init__(self, args):
        super().__init__(args)
        self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
        self.proc = None
        logpath = _ensure_log_dir()
        self.logger = _setup_logger(logpath)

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
        try:
            # Determine exe to spawn. When packaged, sys.executable points to the exe.
            exe = sys.executable
            # Default config/state paths are handled by the child run-loop; we just ask it to run-loop.
            cmd = [exe, "--config", "", "--state-dir", "", "run-loop"]
            # If the binary supports --service to run as service and handoff, avoid recursion.
            # We explicitly spawn run-loop to keep stop semantics simple.
            self.logger.info("Spawning child: %s", " ".join(cmd))
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
            )

            # Relay child's stdout to our log conservatively
            while True:
                rc = win32event.WaitForSingleObject(self.hWaitStop, 1000)
                # Read available lines without blocking
                if self.proc:
                    try:
                        line = self.proc.stdout.readline()
                        if line:
                            self.logger.info(line.rstrip())
                    except Exception:
                        pass
                    if self.proc.poll() is not None:
                        self.logger.info(
                            "Child process exited with code %s", str(self.proc.returncode)
                        )
                        break
                if rc == win32event.WAIT_OBJECT_0:
                    self.logger.info("Stop event set; terminating child if running")
                    if self.proc and self.proc.poll() is None:
                        try:
                            self.proc.terminate()
                        except Exception:
                            try:
                                self.proc.kill()
                            except Exception:
                                pass
                    break
        except Exception as e:
            try:
                self.logger.exception("Service exception: %s", e)
            except Exception:
                pass
        finally:
            self.logger.info("Service stopped")


def run_service():
    if win32serviceutil is None:
        raise RuntimeError("pywin32 is required to run the Windows service")
    win32serviceutil.HandleCommandLine(BaselinerService)
