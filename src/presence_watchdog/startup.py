"""Start with Windows, and shortcuts to the app. Per user; no administrator.

Everything here is one .lnk file in a folder of the current user.
"""

from __future__ import annotations

import winreg
from enum import Enum
from pathlib import Path

import win32com.client

from .control import launcher
from .paths import ROOT

SHORTCUT_NAME = "Presence Watchdog.lnk"  # same name as scripts/install-autostart.ps1
_APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"


class Autostart(str, Enum):
    OFF = "off"
    ON = "on"
    DISABLED_BY_WINDOWS = "disabled_by_windows"  # switched off in Task Manager or Settings
    OTHER_TARGET = "other_target"  # a shortcut exists but starts something else


def special_folder(name: str) -> Path:
    """'Startup', 'Programs' (Start menu) or 'Desktop' of the current user."""
    return Path(win32com.client.Dispatch("WScript.Shell").SpecialFolders(name))


def _command(command: str) -> tuple[Path, str]:
    """(program, arguments) for a shortcut that runs this command."""
    program, *before = launcher()
    return Path(program), " ".join([*before, command])


def _write_shortcut(path: Path, command: str, description: str) -> None:
    program, arguments = _command(command)
    shortcut = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(path))
    shortcut.TargetPath = str(program)
    shortcut.Arguments = arguments
    shortcut.WorkingDirectory = str(ROOT)
    shortcut.Description = description
    shortcut.Save()


def _points_here(path: Path, command: str) -> bool:
    program, arguments = _command(command)
    shortcut = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(path))
    return (
        Path(shortcut.TargetPath) == program
        and shortcut.Arguments == arguments
        and Path(shortcut.WorkingDirectory) == ROOT
    )


def _disabled_in_windows(name: str) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _APPROVED_KEY) as key:
            value, _ = winreg.QueryValueEx(key, name)
    except OSError:
        return False
    return bool(value) and bool(value[0] & 1)  # odd first byte = disabled


_RUN = "run"
_GUI = "gui"


def autostart_state(folder: Path | None = None) -> Autostart:
    path = (folder or special_folder("Startup")) / SHORTCUT_NAME
    if not path.exists():
        return Autostart.OFF
    if not _points_here(path, _RUN):
        return Autostart.OTHER_TARGET
    if _disabled_in_windows(SHORTCUT_NAME):
        return Autostart.DISABLED_BY_WINDOWS
    return Autostart.ON


def set_autostart(enabled: bool, folder: Path | None = None) -> None:
    path = (folder or special_folder("Startup")) / SHORTCUT_NAME
    if enabled:
        _write_shortcut(path, _RUN, "Lock Windows when the owner is away")
    else:
        path.unlink(missing_ok=True)


def has_app_shortcut(place: str, folder: Path | None = None) -> bool:
    return ((folder or special_folder(place)) / SHORTCUT_NAME).exists()


def set_app_shortcut(place: str, enabled: bool, folder: Path | None = None) -> None:
    """place: 'Programs' (Start menu) or 'Desktop'. Opens the app window."""
    if place not in ("Programs", "Desktop"):
        raise ValueError(place)
    path = (folder or special_folder(place)) / SHORTCUT_NAME
    if enabled:
        _write_shortcut(path, _GUI, "Open Presence Watchdog")
    else:
        path.unlink(missing_ok=True)
