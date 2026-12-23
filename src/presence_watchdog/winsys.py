"""Small Windows helpers: lock, session state, single instance, stop signal."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

import pywintypes
import win32api
import win32event
import winerror

from .paths import INSTANCE

_MUTEX_NAME = f"Local\\PresenceWatchdog.Instance{INSTANCE}"
_STOP_EVENT_NAME = f"Local\\PresenceWatchdog.Stop{INSTANCE}"
_SYNCHRONIZE = 0x00100000

_WTS_CURRENT_SESSION = 0xFFFFFFFF
_WTS_SESSION_INFO_EX = 25
_WTS_SESSIONSTATE_LOCK = 0
_WTS_SESSIONSTATE_UNLOCK = 1
_SM_REMOTESESSION = 0x1000

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_ES_SYSTEM_REQUIRED = 0x00000001
_ES_DISPLAY_REQUIRED = 0x00000002
_ES_CONTINUOUS = 0x80000000
_kernel32.SetThreadExecutionState.argtypes = [wintypes.DWORD]
_kernel32.SetThreadExecutionState.restype = wintypes.DWORD

_wtsapi32.WTSQuerySessionInformationW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(wintypes.DWORD),
]
_wtsapi32.WTSQuerySessionInformationW.restype = wintypes.BOOL
_wtsapi32.WTSFreeMemory.argtypes = [ctypes.c_void_p]


class _SessionInfoHead(ctypes.Structure):
    # Start of WTSINFOEXW. The union that follows `level` is 8-byte aligned.
    _fields_ = [
        ("level", wintypes.DWORD),
        ("padding", wintypes.DWORD),
        ("session_id", wintypes.ULONG),
        ("session_state", ctypes.c_int),
        ("session_flags", ctypes.c_long),
    ]


def is_session_locked() -> bool | None:
    """True or False; None if Windows would not say."""
    pointer = ctypes.c_void_p()
    size = wintypes.DWORD()
    if not _wtsapi32.WTSQuerySessionInformationW(
        None, _WTS_CURRENT_SESSION, _WTS_SESSION_INFO_EX, ctypes.byref(pointer), ctypes.byref(size)
    ):
        return None
    try:
        if size.value < ctypes.sizeof(_SessionInfoHead):
            return None
        info = ctypes.cast(pointer, ctypes.POINTER(_SessionInfoHead)).contents
        if info.level != 1:
            return None
        if info.session_flags == _WTS_SESSIONSTATE_LOCK:
            return True
        if info.session_flags == _WTS_SESSIONSTATE_UNLOCK:
            return False
        return None
    finally:
        _wtsapi32.WTSFreeMemory(pointer)


def is_remote_session() -> bool:
    return bool(_user32.GetSystemMetrics(_SM_REMOTESESSION))


def seconds_since_input() -> float | None:
    """Time since the last keyboard or mouse input in this session. Only the
    time: nothing about what was typed."""
    try:
        ticks = win32api.GetTickCount() - win32api.GetLastInputInfo()
    except pywintypes.error:
        return None
    return (ticks & 0xFFFFFFFF) / 1000.0  # the tick counter wraps after 49 days


def keep_screen_on(on: bool) -> bool:
    """Hold off the display and sleep timeouts, or stop doing so.

    Windows ties this to the calling thread, so call it from the same long-lived
    thread each time. It ends by itself when that thread ends.
    """
    flags = _ES_CONTINUOUS | (_ES_DISPLAY_REQUIRED | _ES_SYSTEM_REQUIRED if on else 0)
    return bool(_kernel32.SetThreadExecutionState(flags))


def lock_workstation() -> bool:
    return bool(_user32.LockWorkStation())


class SingleInstance:
    """Holds a named mutex. `acquired` is False if another copy is running."""

    def __init__(self, name: str = _MUTEX_NAME):
        self._handle = win32event.CreateMutex(None, False, name)
        self.acquired = win32api.GetLastError() != winerror.ERROR_ALREADY_EXISTS

    def release(self) -> None:
        if self._handle:
            win32api.CloseHandle(self._handle)
            self._handle = None


class StopSignal:
    """A named event, so that other processes can end the running watchdog."""

    def __init__(self):
        self._handle = win32event.CreateEvent(None, True, False, _STOP_EVENT_NAME)

    def clear(self) -> None:
        win32event.ResetEvent(self._handle)

    def set(self) -> None:
        win32event.SetEvent(self._handle)

    def wait(self, seconds: float) -> bool:
        """Sleep up to `seconds`; True if a stop was requested."""
        result = win32event.WaitForSingleObject(self._handle, int(seconds * 1000))
        return result == win32event.WAIT_OBJECT_0


def is_running() -> bool:
    """Is the watchdog running?

    This only opens the mutex. Creating it, even briefly, could make a watchdog
    that is just starting believe that another copy exists.
    """
    try:
        handle = win32event.OpenMutex(_SYNCHRONIZE, False, _MUTEX_NAME)
    except pywintypes.error as error:
        return error.winerror == winerror.ERROR_ACCESS_DENIED
    win32api.CloseHandle(handle)
    return True
