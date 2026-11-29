"""How the GUI talks to the watchdog, which is a separate process.

Watchdog to GUI: data/status.json, rewritten when something changes and at least
every few seconds. GUI to watchdog: start a process, set the stop event, or post
a pause message to its tray window. Whether it runs at all is decided by the
mutex, never by the file (a crashed process leaves a stale file).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pywintypes
import win32con
import win32gui

from . import winsys
from .paths import APP_EXE, FROZEN, INSTANCE, ROOT, STATUS_FILE

TRAY_CLASS = f"PresenceWatchdogTray{INSTANCE}"
# wParam: seconds to pause; 0 resumes.
WM_PAUSE = win32con.WM_APP + 1

_HEARTBEAT_S = 5.0


class StatusWriter:
    """Used by the watchdog. Safe against a reader opening the file mid-write."""

    def __init__(self, path: Path = STATUS_FILE, mode: str = "protect"):
        self.path = path
        self.state: dict = {"pid": os.getpid(), "mode": mode, "status": "Starting", "paused_until": 0.0,
                            "last_check": None}
        self._written = 0.0

    def update(self, **changes) -> None:
        changed = any(self.state.get(k) != v for k, v in changes.items())
        self.state.update(changes)
        now = time.time()
        if not changed and now - self._written < _HEARTBEAT_S:
            return
        self.state["updated"] = now
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(self.state), encoding="utf-8")
            temporary.replace(self.path)
            self._written = now
        except OSError:
            # The reader may hold the file for an instant; the next write retries.
            temporary.unlink(missing_ok=True)


def read_status(path: Path = STATUS_FILE) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def is_protecting() -> bool:
    """True while a watchdog that can really lock is running.

    If in doubt (no status yet), the answer is yes.
    """
    if not winsys.is_running():
        return False
    return (read_status() or {}).get("mode") != "test"


def pythonw() -> Path:
    candidate = Path(sys.executable).with_name("pythonw.exe")
    return candidate if candidate.exists() else Path(sys.executable)


def launcher() -> list[str]:
    """The command that starts this program without a console window.

    Add a command such as "run" or "gui" after it.
    """
    if FROZEN:
        return [str(ROOT / APP_EXE)]
    return [str(pythonw()), "-m", "presence_watchdog"]


def _spawn(*arguments: str) -> subprocess.Popen:
    return subprocess.Popen(
        [*launcher(), *arguments],
        cwd=ROOT,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def start_watchdog(test_mode: bool) -> None:
    _spawn("run", *(["--dry-run"] if test_mode else []))


def open_gui() -> None:
    _spawn("gui")


def stop_watchdog(timeout_s: float = 20.0) -> bool:
    """Ask the watchdog to stop and wait for it. True once it is gone."""
    if not winsys.is_running():
        return True
    winsys.StopSignal().set()
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        if not winsys.is_running():
            return True
        time.sleep(0.2)
    return False


def send_pause(seconds: float) -> bool:
    """Pause (seconds > 0) or resume (0). False if there is no watchdog."""
    try:
        window = win32gui.FindWindow(TRAY_CLASS, None)
        if not window:
            return False
        win32gui.PostMessage(window, WM_PAUSE, int(seconds), 0)
        return True
    except pywintypes.error:
        return False
