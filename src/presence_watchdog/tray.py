"""Notification-area icon with a menu, built on pywin32 (no extra package)."""

from __future__ import annotations

import os
import threading

import win32api
import win32con
import win32gui

from .auth import Gate
from .control import TRAY_CLASS, WM_PAUSE, open_gui
from .paths import LOG_FILE
from .service import PauseControl

_TRAY_MESSAGE = win32con.WM_USER + 1
_OPEN_APP, _PAUSE_15, _PAUSE_60, _RESUME, _OPEN_LOG, _QUIT = range(1000, 1006)
_IDI_SHIELD = 32518  # stock Windows shield icon; win32con has no name for it
_MAX_PAUSE_S = 24 * 3600


class TrayIcon:
    """Must be created and run on the same thread (the main one)."""

    def __init__(
        self, pause: PauseControl, on_quit, on_pause_changed=lambda: None, gate: Gate | None = None
    ):
        self._gate = gate
        self._asking = threading.Lock()
        self._pause = pause
        self._on_quit = on_quit
        self._on_pause_changed = on_pause_changed
        self._status = "Starting"
        self._guard = threading.Lock()
        self._icon = win32gui.LoadIcon(0, _IDI_SHIELD)
        self._taskbar_created = win32gui.RegisterWindowMessage("TaskbarCreated")

        window_class = win32gui.WNDCLASS()
        window_class.hInstance = win32api.GetModuleHandle(None)
        window_class.lpszClassName = TRAY_CLASS
        window_class.lpfnWndProc = {
            _TRAY_MESSAGE: self._on_tray,
            WM_PAUSE: self._on_pause_message,
            win32con.WM_COMMAND: self._on_command,
            win32con.WM_CLOSE: self._on_close,
            win32con.WM_DESTROY: self._on_destroy,
            self._taskbar_created: self._on_taskbar_created,
        }
        atom = win32gui.RegisterClass(window_class)
        self._window = win32gui.CreateWindow(
            atom, "Presence Watchdog", 0, 0, 0, 0, 0, 0, 0, window_class.hInstance, None
        )
        self._add()

    def _data(self, flags: int, *extra):
        tip = f"Presence Watchdog: {self._status}"[:127]
        return (self._window, 0, flags, _TRAY_MESSAGE, self._icon, tip, *extra)

    def _add(self) -> None:
        try:
            win32gui.Shell_NotifyIcon(
                win32gui.NIM_ADD, self._data(win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP)
            )
        except win32gui.error:
            pass  # taskbar not ready yet; TaskbarCreated will call us again

    # set_status, notify and close may be called from the worker thread.
    def set_status(self, text: str) -> None:
        with self._guard:
            if text == self._status:
                return
            self._status = text
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, self._data(win32gui.NIF_TIP))
            except win32gui.error:
                pass

    def notify(self, text: str) -> None:
        with self._guard:
            try:
                win32gui.Shell_NotifyIcon(
                    win32gui.NIM_MODIFY,
                    self._data(win32gui.NIF_INFO, text[:255], 10000, "Presence Watchdog", win32gui.NIIF_INFO),
                )
            except win32gui.error:
                pass

    def close(self) -> None:
        win32gui.PostMessage(self._window, win32con.WM_CLOSE, 0, 0)

    def run(self) -> None:
        win32gui.PumpMessages()

    def _on_tray(self, window, _message, _wparam, lparam):
        if lparam == win32con.WM_LBUTTONUP:
            open_gui()  # a second window is prevented by the GUI itself
        elif lparam == win32con.WM_RBUTTONUP:
            self._show_menu()
        return 0

    def _on_pause_message(self, _window, _message, wparam, _lparam):
        if wparam:
            self._pause.pause(min(wparam, _MAX_PAUSE_S))
        else:
            self._pause.resume()
        self._on_pause_changed()
        return 0

    def _show_menu(self) -> None:
        menu = win32gui.CreatePopupMenu()
        paused = self._pause.remaining()
        status = f"Paused, {paused / 60:.0f} min left" if paused else self._status
        win32gui.AppendMenu(menu, win32con.MF_STRING | win32con.MF_GRAYED, 0, status)
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        for command, label in (
            (_OPEN_APP, "Open Presence Watchdog"),
            (_PAUSE_15, "Pause for 15 minutes"),
            (_PAUSE_60, "Pause for 1 hour"),
            (_RESUME, "Resume"),
            (_OPEN_LOG, "Open log"),
            (_QUIT, "Quit (stop protection)"),
        ):
            win32gui.AppendMenu(menu, win32con.MF_STRING, command, label)
        x, y = win32gui.GetCursorPos()
        win32gui.SetForegroundWindow(self._window)
        win32gui.TrackPopupMenu(menu, win32con.TPM_LEFTALIGN, x, y, 0, self._window, None)
        win32gui.PostMessage(self._window, win32con.WM_NULL, 0, 0)
        win32gui.DestroyMenu(menu)

    def _on_command(self, _window, _message, wparam, _lparam):
        command = win32api.LOWORD(wparam)
        if command == _OPEN_APP:
            open_gui()
        elif command in (_PAUSE_15, _PAUSE_60):
            seconds = {_PAUSE_15: 15 * 60, _PAUSE_60: 60 * 60}[command]
            self._guarded(
                "pause protection",
                lambda: win32gui.PostMessage(self._window, WM_PAUSE, seconds, 0),
            )
        elif command == _RESUME:
            self._on_pause_message(None, None, 0, 0)
        elif command == _OPEN_LOG and LOG_FILE.exists():
            os.startfile(LOG_FILE, "open")
        elif command == _QUIT:
            self._guarded("stop protection", self.close)
        return 0

    def _guarded(self, action: str, then) -> None:
        """Run then() once Windows Hello allows it.

        The check runs on its own thread so that the tray keeps responding, so
        then() must be safe to call from another thread.
        """
        if self._gate is None or not self._gate.needed():
            then()
            return
        if not self._asking.acquire(blocking=False):
            return  # a prompt is already open

        def ask() -> None:
            try:
                answer = self._gate.check(action)
                if answer.message:
                    self.notify(answer.message)
                if answer.allowed:
                    then()
            finally:
                self._asking.release()

        threading.Thread(target=ask, daemon=True).start()

    def _on_taskbar_created(self, *_args):
        self._add()  # Explorer restarted
        return 0

    def _on_close(self, window, *_args):
        self._on_quit()
        win32gui.DestroyWindow(window)
        return 0

    def _on_destroy(self, window, *_args):
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (window, 0))
        except win32gui.error:
            pass
        win32gui.PostQuitMessage(0)
        return 0
