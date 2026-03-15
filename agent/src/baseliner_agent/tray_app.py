from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

try:
    import pystray  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional dependency
    pystray = None  # type: ignore[assignment]

try:
    from PIL import Image, ImageDraw, ImageOps  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional dependency
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]

try:
    import win32api
    import win32event
except Exception:  # pragma: no cover - non-Windows hosts or missing pywin32
    win32api = None  # type: ignore[assignment]
    win32event = None  # type: ignore[assignment]

from .ui_broker_client import UI_BROKER_PIPE_NAME, get_snapshot_from_broker

SINGLE_INSTANCE_MUTEX_NAME = "Local\\BaselinerAgentTraySingleton.v1"
ERROR_ALREADY_EXISTS = 183
TRAY_ICON_SIZE = 64
TRAY_ICON_ASSET_RELATIVE = Path("baseliner_assets") / "tray_logo.png"
TRAY_ICON_ASSET_INTERNAL_RELATIVE = Path("_internal") / TRAY_ICON_ASSET_RELATIVE


def _tray_logs_dir() -> Path:
    local_appdata = str(os.environ.get("LOCALAPPDATA", "") or "").strip()
    if local_appdata:
        return Path(f"{local_appdata}\\Baseliner\\logs")

    appdata = str(os.environ.get("APPDATA", "") or "").strip()
    if appdata:
        return Path(f"{appdata}\\Baseliner\\logs")

    return Path.home() / ".baseliner" / "logs"


def _ensure_logger() -> tuple[logging.Logger, Path]:
    logs_dir = _tray_logs_dir()
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / "tray.log"

    logger = logging.getLogger("baseliner.tray")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = RotatingFileHandler(
            str(log_path),
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)
    return logger, logs_dir


def _build_fallback_icon(tier: str):
    if Image is None or ImageDraw is None:  # pragma: no cover - guarded by run check
        return None
    size = TRAY_ICON_SIZE
    color = {
        "healthy": "#2ecc71",
        "warning": "#f1c40f",
        "error": "#e74c3c",
        "unknown": "#7f8c8d",
    }.get(str(tier or "").lower(), "#7f8c8d")

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, size - 8, size - 8), fill=color)
    draw.ellipse((18, 18, size - 18, size - 18), fill=(255, 255, 255, 235))
    return img


def _logo_candidate_paths() -> list[Path]:
    candidates: list[Path] = []
    module_dir = Path(__file__).resolve().parent
    candidates.append(module_dir / "assets" / "tray_logo.png")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.insert(0, exe_dir / TRAY_ICON_ASSET_INTERNAL_RELATIVE)
        candidates.insert(1, exe_dir / TRAY_ICON_ASSET_RELATIVE)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            meipass_dir = Path(str(meipass))
            candidates.insert(0, meipass_dir / TRAY_ICON_ASSET_INTERNAL_RELATIVE)
            candidates.insert(1, meipass_dir / TRAY_ICON_ASSET_RELATIVE)
    return candidates


def _load_logo_icon(size: int = TRAY_ICON_SIZE) -> tuple[Any | None, Path | None]:
    if Image is None:
        return None, None
    for candidate in _logo_candidate_paths():
        try:
            if not candidate.exists():
                continue
            img = Image.open(candidate).convert("RGBA")
            if img.size != (size, size):
                img = img.resize((size, size), Image.Resampling.LANCZOS)
            return img, candidate
        except Exception:
            continue
    return None, None


def _grayscale_icon(icon: Any):
    if Image is None or ImageOps is None:
        return icon
    alpha = icon.getchannel("A") if "A" in str(getattr(icon, "mode", "")) else None
    gray = ImageOps.grayscale(icon).convert("RGBA")
    if alpha is not None:
        gray.putalpha(alpha)
    return gray


def _snapshot_is_offline(snapshot: dict[str, Any]) -> bool:
    issues = {str(x) for x in (snapshot.get("issues") or [])}
    if issues.intersection(
        {
            "service_missing",
            "service_not_running",
            "last_http_ok_unknown",
            "http_stale",
            "http_stale_critical",
        }
    ):
        return True

    raw_agent = snapshot.get("agent")
    agent = raw_agent if isinstance(raw_agent, dict) else {}
    service_state = str(agent.get("service_state") or "").upper()
    if service_state and service_state != "RUNNING":
        return True

    raw_connection = snapshot.get("connection")
    connection = raw_connection if isinstance(raw_connection, dict) else {}
    if not connection.get("last_http_ok_at"):
        return True
    return False


def _icon_for_snapshot(snapshot: dict[str, Any], *, color_icon: Any, gray_icon: Any):
    if _snapshot_is_offline(snapshot):
        return gray_icon.copy()
    return color_icon.copy()


def _open_path(path: Path) -> None:
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
        return
    raise RuntimeError("Open path is only supported on Windows")


def _acquire_single_instance_lock() -> tuple[object | None, bool]:
    if win32event is None or win32api is None:
        return None, False
    try:
        handle = win32event.CreateMutex(None, True, SINGLE_INSTANCE_MUTEX_NAME)
        already_running = int(win32api.GetLastError()) == int(ERROR_ALREADY_EXISTS)
        if already_running:
            try:
                win32api.CloseHandle(handle)
            except Exception:
                pass
            return None, True
        return handle, False
    except Exception:
        return None, False


def _release_single_instance_lock(handle: object | None) -> None:
    if handle is None or win32event is None or win32api is None:
        return
    try:
        win32event.ReleaseMutex(handle)
    except Exception:
        pass
    try:
        win32api.CloseHandle(handle)
    except Exception:
        pass


class _TrayApp:
    def __init__(
        self,
        *,
        state_dir: Path,
        config_path: Path,
        refresh_seconds: int,
        pipe_name: str,
    ) -> None:
        self.state_dir = state_dir
        self.config_path = config_path
        self.refresh_seconds = max(2, int(refresh_seconds))
        self.pipe_name = str(pipe_name or UI_BROKER_PIPE_NAME).strip() or UI_BROKER_PIPE_NAME
        self.logger, self.logs_dir = _ensure_logger()

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._window_open = False
        self._single_instance_mutex: object | None = None

        self._snapshot = self._load_snapshot()
        self._startup_enabled = False
        self._icon: Any | None = None
        loaded_icon, icon_path = _load_logo_icon(TRAY_ICON_SIZE)
        self._color_icon = loaded_icon or _build_fallback_icon("healthy")
        self._gray_icon = _grayscale_icon(self._color_icon)
        self._icon_path = icon_path

    def _load_snapshot(self) -> dict:
        try:
            return get_snapshot_from_broker(
                pipe_name=self.pipe_name,
                timeout_ms=max(500, self.refresh_seconds * 500),
            )
        except Exception as exc:
            # Broker-first: show degraded local snapshot when broker is unavailable.
            from .ui_snapshot import collect_ui_snapshot

            snap = collect_ui_snapshot(state_dir=self.state_dir, config_path=self.config_path)
            issues = [str(x) for x in (snap.get("issues") or [])]
            if "ui_broker_unavailable" not in issues:
                issues.insert(0, "ui_broker_unavailable")
            snap["issues"] = issues
            if str(snap.get("tier") or "").lower() == "healthy":
                snap["tier"] = "warning"
            snap["broker_error"] = str(exc)
            return snap

    def run(self) -> int:
        if pystray is None or Image is None or ImageDraw is None:
            print(
                "[ERROR] tray mode requires optional dependencies: pystray and Pillow",
                file=sys.stderr,
            )
            return 1

        from .tray_startup import is_tray_startup_enabled

        self._startup_enabled = is_tray_startup_enabled()

        self.logger.info(
            "Tray app starting refresh=%ss state_dir=%s config=%s pipe=%s logs_dir=%s icon=%s",
            self.refresh_seconds,
            self.state_dir,
            self.config_path,
            self.pipe_name,
            self.logs_dir,
            str(self._icon_path) if self._icon_path else "fallback",
        )

        self._single_instance_mutex, already_running = _acquire_single_instance_lock()
        if already_running:
            self.logger.info("Tray is already running; skipping duplicate instance")
            return 0

        poll = threading.Thread(target=self._poll_loop, daemon=True)
        poll.start()

        menu = pystray.Menu(
            pystray.MenuItem("Open Baseliner Status", self._on_open_status, default=True),
            pystray.MenuItem("Open Logs Folder", self._on_open_logs),
            pystray.MenuItem("Create Support Bundle", self._on_create_support_bundle),
            pystray.MenuItem(
                "Start at Login",
                self._on_toggle_startup,
                checked=lambda _item: bool(self._startup_enabled),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", self._on_exit),
        )

        self._icon = pystray.Icon(
            "BaselinerAgentTray",
            icon=_icon_for_snapshot(
                self._snapshot,
                color_icon=self._color_icon,
                gray_icon=self._gray_icon,
            ),
            title=self._title_text(),
            menu=menu,
        )
        try:
            self._icon.run()
            self._stop.set()
            return 0
        finally:
            _release_single_instance_lock(self._single_instance_mutex)
            self._single_instance_mutex = None

    def _title_text(self) -> str:
        tier = str(self._snapshot.get("tier") or "unknown").upper()
        service = str((self._snapshot.get("agent") or {}).get("service_state") or "UNKNOWN")
        return f"Baseliner Agent - {tier} ({service})"

    def _poll_loop(self) -> None:
        from .tray_startup import is_tray_startup_enabled

        while not self._stop.is_set():
            try:
                snap = self._load_snapshot()
                startup_enabled = is_tray_startup_enabled()
                with self._lock:
                    self._snapshot = snap
                    self._startup_enabled = startup_enabled
                self._update_icon()
            except Exception as exc:
                self.logger.warning("Snapshot refresh failed: %s", exc)
            self._stop.wait(self.refresh_seconds)

    def _update_icon(self) -> None:
        if self._icon is None:
            return
        try:
            self._icon.icon = _icon_for_snapshot(
                self._snapshot,
                color_icon=self._color_icon,
                gray_icon=self._gray_icon,
            )
            self._icon.title = self._title_text()
            self._icon.update_menu()
        except Exception as exc:
            self.logger.warning("Icon refresh failed: %s", exc)

    def _notify(self, title: str, message: str) -> None:
        if self._icon is None:
            return
        try:
            self._icon.notify(message, title)
        except Exception:
            return

    def _on_open_logs(self, _icon, _item) -> None:
        try:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
            _open_path(self.logs_dir)
        except Exception as exc:
            self.logger.warning("Open logs failed: %s", exc)
            self._notify("Baseliner Agent", f"Failed to open logs folder: {exc}")

    def _on_create_support_bundle(self, _icon, _item) -> None:
        threading.Thread(target=self._create_support_bundle_worker, daemon=True).start()

    def _create_support_bundle_worker(self) -> None:
        try:
            path = None
            try:
                from .ui_broker_client import request_ui_broker

                response = request_ui_broker(
                    method="CreateSupportBundle",
                    params={"since_hours": 24, "max_run_logs": 50, "include_queue": True},
                    pipe_name=self.pipe_name,
                    timeout_ms=5000,
                )
                result = response.get("result") or {}
                path_raw = str(result.get("path") or "").strip()
                path = Path(path_raw) if path_raw else None
            except Exception:
                path = None

            if path is None:
                cmd = self._self_command(
                    [
                        "--config",
                        str(self.config_path),
                        "--state-dir",
                        str(self.state_dir),
                        "support-bundle",
                    ]
                )
                cp = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    shell=False,
                    timeout=180,
                )
                if cp.returncode != 0:
                    raise RuntimeError((cp.stderr or cp.stdout or "support-bundle failed").strip())

                out = (cp.stdout or "").strip().splitlines()
                path = Path(out[-1].strip()) if out else None

            if not path or not path.exists():
                raise RuntimeError("support bundle path not found in command output")

            self.logger.info("Support bundle created: %s", path)
            self._notify("Baseliner Agent", f"Support bundle created: {path.name}")
            try:
                _open_path(path)
            except Exception:
                pass
        except Exception as exc:
            self.logger.warning("Support bundle creation failed: %s", exc)
            self._notify("Baseliner Agent", f"Support bundle failed: {exc}")

    def _on_toggle_startup(self, _icon, _item) -> None:
        from .tray_startup import (
            build_tray_startup_command,
            disable_tray_startup,
            enable_tray_startup,
            is_tray_startup_enabled,
        )

        try:
            if is_tray_startup_enabled():
                ok = disable_tray_startup()
                self._startup_enabled = False if ok else self._startup_enabled
                msg = "Tray autostart disabled" if ok else "Failed to disable tray autostart"
            else:
                command = build_tray_startup_command(
                    config_path=self.config_path,
                    state_dir=self.state_dir,
                )
                ok = enable_tray_startup(command)
                self._startup_enabled = True if ok else self._startup_enabled
                msg = "Tray autostart enabled" if ok else "Failed to enable tray autostart"

            self.logger.info(msg)
            self._notify("Baseliner Agent", msg)
            self._update_icon()
        except Exception as exc:
            self.logger.warning("Startup toggle failed: %s", exc)
            self._notify("Baseliner Agent", f"Startup toggle failed: {exc}")

    def _on_open_status(self, _icon, _item) -> None:
        with self._lock:
            if self._window_open:
                return
            self._window_open = True
        threading.Thread(target=self._status_window_worker, daemon=True).start()

    def _status_window_worker(self) -> None:
        try:
            import tkinter as tk
            from tkinter import ttk

            from .ui_snapshot import format_snapshot_text

            root = tk.Tk()
            root.title("Baseliner Agent Status")
            root.geometry("760x560")
            root.minsize(560, 420)

            frame = ttk.Frame(root, padding=12)
            frame.pack(fill="both", expand=True)
            ttk.Label(frame, text="Baseliner Agent Status").pack(anchor="w")

            text = tk.Text(frame, wrap="word")
            text.pack(fill="both", expand=True, pady=(8, 8))

            def _render() -> None:
                snap = self._load_snapshot()
                body = format_snapshot_text(snap)
                text.configure(state="normal")
                text.delete("1.0", "end")
                text.insert("1.0", body)
                text.configure(state="disabled")

            def _copy() -> None:
                body = text.get("1.0", "end")
                root.clipboard_clear()
                root.clipboard_append(body)

            def _close() -> None:
                try:
                    root.destroy()
                except Exception:
                    pass

            actions = ttk.Frame(frame)
            actions.pack(fill="x")
            ttk.Button(actions, text="Refresh", command=_render).pack(side="left")
            ttk.Button(actions, text="Copy", command=_copy).pack(side="left", padx=(8, 0))
            ttk.Button(actions, text="Close", command=_close).pack(side="right")

            def _auto_refresh() -> None:
                if not root.winfo_exists():
                    return
                _render()
                root.after(self.refresh_seconds * 1000, _auto_refresh)

            root.protocol("WM_DELETE_WINDOW", _close)
            _render()
            root.after(self.refresh_seconds * 1000, _auto_refresh)
            root.mainloop()
        except Exception as exc:
            self.logger.warning("Status window failed: %s", exc)
            self._notify("Baseliner Agent", f"Status window failed: {exc}")
        finally:
            with self._lock:
                self._window_open = False

    def _on_exit(self, icon, _item) -> None:
        self.logger.info("Tray app exiting")
        self._stop.set()
        try:
            icon.stop()
        except Exception:
            pass

    @staticmethod
    def _self_command(extra_args: list[str]) -> list[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable, *extra_args]
        return [sys.executable, "-m", "baseliner_agent", *extra_args]


def run_tray(
    *,
    state_dir: str | Path,
    config_path: str | Path,
    refresh_seconds: int = 5,
    pipe_name: str = UI_BROKER_PIPE_NAME,
) -> int:
    app = _TrayApp(
        state_dir=Path(state_dir),
        config_path=Path(config_path),
        refresh_seconds=int(refresh_seconds),
        pipe_name=pipe_name,
    )
    return app.run()
