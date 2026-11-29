"""Ask for Windows Hello before an action that weakens protection.

Windows does the checking (face, fingerprint or PIN). This program only gets back
"verified" or why not; it never sees a face from Hello, a PIN or a password.

This raises the bar for somebody at an unlocked laptop. It is not a security
boundary: they can still end the process or edit the files (see README).
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import load_config
from .paths import CONFIG_FILE

log = logging.getLogger("presence_watchdog")

VERIFIED = "VERIFIED"
# Windows Hello cannot be used at all. Refusing here would leave the owner unable
# to stop their own watchdog, and changing Hello's setup needs their credentials.
_UNAVAILABLE = {"DEVICE_NOT_PRESENT", "NOT_CONFIGURED_FOR_USER", "DISABLED_BY_POLICY"}
_REFUSALS = {
    "CANCELED": "The Windows Hello check was cancelled.",
    "RETRIES_EXHAUSTED": "Windows Hello did not recognise you after several tries.",
    "DEVICE_BUSY": "Windows Hello is busy. Try again in a moment.",
}
_ESCAPE = (
    "If Windows Hello is broken, put the line require_windows_hello = false under [app] "
    f"in {CONFIG_FILE}."
)

_HELLO_WINDOW_CLASS = "Credential Dialog Xaml Host"


@dataclass(frozen=True)
class Answer:
    allowed: bool
    message: str = ""
    unverified: bool = False  # allowed only because Hello cannot be used


def _bring_prompt_forward(stop: threading.Event) -> None:
    """A prompt opened from a background program can appear behind other windows."""
    import pywintypes
    import win32gui

    for _ in range(40):
        if stop.wait(0.15):
            return
        try:
            window = win32gui.FindWindow(_HELLO_WINDOW_CLASS, None)
            if window:
                win32gui.SetForegroundWindow(window)
                return
        except pywintypes.error:
            pass  # Windows may refuse to move the focus


async def _ask(message: str) -> str:
    from winrt.windows.security.credentials.ui import (
        UserConsentVerifier,
        UserConsentVerifierAvailability,
    )

    availability = await UserConsentVerifier.check_availability_async()
    if availability != UserConsentVerifierAvailability.AVAILABLE:
        return availability.name
    result = await UserConsentVerifier.request_verification_async(message)
    return result.name


def availability() -> str:
    """Whether Windows Hello can be used, e.g. "AVAILABLE". Shows no prompt."""

    async def ask() -> str:
        from winrt.windows.security.credentials.ui import UserConsentVerifier

        return (await UserConsentVerifier.check_availability_async()).name

    try:
        return asyncio.run(ask())
    except Exception as error:
        return f"could not be asked: {error}"


def windows_hello(message: str) -> str:
    """Show the Windows Hello prompt and wait. Returns the result's name.

    Blocks until the user answers: do not call it on a user-interface thread.
    """
    stop = threading.Event()
    threading.Thread(target=_bring_prompt_forward, args=(stop,), daemon=True).start()
    try:
        return asyncio.run(_ask(message))
    finally:
        stop.set()


def file_settings(path: Path) -> Callable[[], tuple[bool, float]]:
    """Gate settings read from the config file each time.

    A file that cannot be read means: ask, and remember nothing.
    """

    def read() -> tuple[bool, float]:
        try:
            options = load_config(path).app
        except Exception:
            return True, 0.0
        return options.require_windows_hello, options.hello_remember_s

    return read


class Gate:
    """Decides whether an action may go ahead.

    `settings` returns (check required, seconds a successful check is remembered).
    """

    def __init__(
        self,
        settings: Callable[[], tuple[bool, float]],
        verify: Callable[[str], str] = windows_hello,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._settings = settings
        self.verify = verify
        self._clock = clock
        self._verified_at: float | None = None

    def needed(self, fresh: bool = False) -> bool:
        required, remember = self._settings()
        if not required:
            return False
        if fresh or self._verified_at is None:
            return True
        return self._clock() - self._verified_at >= remember

    def check(self, action: str, fresh: bool = False) -> Answer:
        """`action` completes the sentence "Confirm it is you to ...".

        `fresh` ignores a remembered check.
        """
        if not self.needed(fresh):
            return Answer(True)
        try:
            result = self.verify(f"Presence Watchdog: confirm it is you to {action}.")
        except Exception as error:
            log.error("Windows Hello check failed to run: %s", error)
            return Answer(False, f"Windows Hello could not be started ({error}). {_ESCAPE}")
        if result == VERIFIED:
            self._verified_at = self._clock()
            log.info("Windows Hello confirmed: %s", action)
            return Answer(True)
        if result in _UNAVAILABLE:
            log.warning("Windows Hello unavailable (%s); allowed without a check: %s", result, action)
            return Answer(
                True,
                "Windows Hello is not available, so this was allowed without checking who you are.",
                unverified=True,
            )
        log.warning("Refused (%s): %s", result, action)
        return Answer(False, _REFUSALS.get(result, f"Windows Hello answered: {result}."))
