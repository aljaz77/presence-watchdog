"""The background loop: wait, check, decide, lock.

All Windows and camera calls are injected, so tests/test_service.py can drive
the loop with fake ones.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from .config import Config
from .policy import LockLoopBreaker, LockPolicy, Verdict

log = logging.getLogger("presence_watchdog")

_IDLE_POLL_S = 1.0
# A gap this much longer than planned means the laptop slept.
_SLEEP_GAP_S = 30.0
# Warn the user after this many checks in a row without a usable camera.
_UNAVAILABLE_WARNING_AFTER = 6
_CAMERA_NAMES = {"color": "colour", "infrared": "infrared"}


class PauseControl:
    """Shared between the tray (writes) and the loop (reads)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._until = 0.0
        self._lock = threading.Lock()

    def pause(self, seconds: float) -> None:
        with self._lock:
            self._until = self._clock() + seconds

    def resume(self) -> None:
        with self._lock:
            self._until = 0.0

    def remaining(self) -> float:
        with self._lock:
            return max(0.0, self._until - self._clock())


class Service:
    def __init__(
        self,
        config: Config,
        check: Callable[[], object],  # returns a checker.CheckResult
        lock: Callable[[], bool],
        session_locked: Callable[[], bool | None],
        remote_session: Callable[[], bool],
        wait: Callable[[float], bool],  # True = stop requested
        pause: PauseControl,
        dry_run: bool = False,
        clock: Callable[[], float] = time.monotonic,
        on_status: Callable[[str], None] = lambda _text: None,
        on_notice: Callable[[str], None] = lambda _text: None,
        on_check: Callable[[object, float], None] = lambda _result, _score: None,
        new_config: Callable[[], Config | None] = lambda: None,
        idle_seconds: Callable[[], float | None] = lambda: None,
        keep_screen_on: Callable[[bool], bool] = lambda _on: True,
        forget_view: Callable[[], None] = lambda: None,
    ):
        self.config = config
        self._check = check
        self._lock = lock
        self._session_locked = session_locked
        self._remote_session = remote_session
        self._wait = wait
        self.pause = pause
        self.dry_run = dry_run
        self._clock = clock
        self._on_status = on_status
        self._notice = on_notice
        self._on_check = on_check
        self._new_config = new_config
        self._idle_seconds = idle_seconds
        self._set_screen_on = keep_screen_on
        self._screen_on = False
        self._forget_view = forget_view
        self.policy = LockPolicy(config.lock)
        self.breaker = LockLoopBreaker(config.lock)
        self._grace_until = clock() + config.timing.grace_after_unlock_s
        self._idle_state = ""
        self._last_verdict: Verdict | None = None
        self._unavailable_count = 0
        self._partial_count = 0

    def apply_config(self, config: Config) -> None:
        """Use new settings from now on. Collected evidence is discarded."""
        self.config = config
        self.policy = LockPolicy(config.lock)
        self.breaker.rules = config.lock
        self._unavailable_count = 0
        self._partial_count = 0
        # A shorter grace period takes effect at once; a longer one does not
        # extend a grace period that is already running.
        self._grace_until = min(self._grace_until, self._clock() + config.timing.grace_after_unlock_s)
        log.info("New settings applied")

    def notify(self, text: str) -> None:
        if self.config.app.show_notifications:
            self._notice(text)

    def _keep_screen_on(self, on: bool) -> None:
        """Only while really watching: otherwise Windows' own timeout is the
        last thing that protects an unattended laptop."""
        if on == self._screen_on:
            return
        if self._set_screen_on(on):
            self._screen_on = on
            log.info("Screen timeout %s", "held off" if on else "back to normal")
        else:
            log.debug("Windows refused to change the screen timeout")

    def run(self) -> None:
        try:
            self._run()
        finally:
            self._keep_screen_on(False)

    def _run(self) -> None:
        delay = _IDLE_POLL_S
        while True:
            before = self._clock()
            if self._wait(delay):
                return
            if self._clock() - before > delay + _SLEEP_GAP_S:
                self._start_grace("computer woke up")
            try:
                delay = self.step()
            except Exception:
                log.exception("Unexpected error; continuing")
                self._on_status("NOT PROTECTING: internal error, see log")
                self.policy.reset()
                self._keep_screen_on(False)
                delay = 10.0

    def _start_grace(self, why: str) -> None:
        self.policy.reset()
        self._forget_view()
        self._grace_until = self._clock() + self.config.timing.grace_after_unlock_s
        log.info("Grace period: %s", why)

    def _idle(self, state: str, status: str) -> float:
        """Enter or stay in a state where no checks happen."""
        self._keep_screen_on(False)
        if state != self._idle_state:
            self._idle_state = state
            self.policy.reset()
            log.info(status)
        self._on_status(status)
        return _IDLE_POLL_S

    def _blocked(self) -> tuple[str, str] | None:
        if self._session_locked() is True:
            return "locked", "Windows is locked; camera released"
        if self._remote_session():
            return "remote", "Remote desktop session; not checking"
        if self.pause.remaining() > 0:
            return "paused", "Paused"
        return None

    def step(self) -> float:
        """Do one round. Returns the number of seconds to wait afterwards."""
        config = self._new_config()
        if config is not None:
            self.apply_config(config)
        blocked = self._blocked()
        if blocked:
            return self._idle(*blocked)
        if self._idle_state:
            self._idle_state = ""
            self._start_grace("resuming checks")
        if self._clock() < self._grace_until:
            self._on_status("Waiting (grace period)")
            return _IDLE_POLL_S

        result = self._check()
        # A check takes a moment. The user may have paused or locked meanwhile.
        blocked = self._blocked()
        if blocked:
            return self._idle(*blocked)

        verdict = result.verdict
        idle_s = self._idle_seconds() if self.config.lock.smart_presence else None
        decision = self.policy.update(verdict, self._clock(), idle_s, result.person)
        # Log changes and everything suspicious, not every quiet check.
        quiet = verdict is self._last_verdict and verdict is Verdict.OWNER
        if not quiet or self.config.app.log_every_check:
            held = f" | held: {decision.held}" if decision.held else ""
            log.info("%s | score %.2f%s", result.summary(), decision.score, held)
        else:
            log.debug("%s", result.summary())
        self._last_verdict = verdict
        failing = self._unavailable_count + 1 if verdict is Verdict.UNAVAILABLE else 0
        self._keep_screen_on(
            not self.config.lock.lock_on_empty_chair and failing < _UNAVAILABLE_WARNING_AFTER
        )
        self._report_availability(verdict, result)
        self._on_check(result, decision.score)

        reason = decision.reason if decision.lock else ""
        limit = self.config.lock.lock_when_camera_unavailable_after
        # With an empty chair allowed, "sees nothing" must not be a way in either.
        # Missing training is no such thing: nobody can switch that on by hand.
        if not self.config.lock.lock_on_empty_chair and self._cut_off(result):
            limit = min(limit or self.config.lock.checks_blocked, self.config.lock.checks_blocked)
        if limit and self._unavailable_count >= limit:
            reason = "camera unavailable"
        if reason:
            self._unavailable_count = 0
            self._do_lock(reason)
            return _IDLE_POLL_S
        # While away, look more often: whoever comes next may not be the owner.
        if decision.counted or decision.away or (limit and self._unavailable_count):
            return self.config.timing.recheck_interval_s
        return self.config.timing.check_interval_s

    @staticmethod
    def _cut_off(result) -> bool:
        """A camera that should work does not (as opposed to: not trained)."""
        return any(
            kind != "profile" and error != "no enrolled samples" for kind, error in result.errors.items()
        )

    def _report_availability(self, verdict: Verdict, result) -> None:
        if verdict is Verdict.UNAVAILABLE:
            self._unavailable_count += 1
            self._on_status("NOT PROTECTING: camera unavailable")
            if self._unavailable_count == _UNAVAILABLE_WARNING_AFTER:
                log.warning("Cameras unavailable: %s", result.errors)
                self.notify("The camera is unavailable. Your laptop is NOT being protected.")
            return
        self._unavailable_count = 0
        # Rule 4: if one camera fails, say so; the check ran with the other one.
        failed = sorted(result.errors)
        if failed:
            self._partial_count += 1
            names = " and ".join(_CAMERA_NAMES.get(kind, kind) for kind in failed)
            untrained = all(result.errors[kind] == "no enrolled samples" for kind in failed)
            problem = "not trained" if untrained else "not working"
            status = f"Watching with one camera: {names} camera {problem}"
            if self._partial_count == _UNAVAILABLE_WARNING_AFTER:
                log.warning("Checking with one camera only: %s", result.errors)
                self.notify(f"The {names} camera is {problem}. Checks continue with the other camera only.")
        else:
            self._partial_count = 0
            status = "Watching"
            if not self.config.infrared.enabled:
                status += " with the colour camera only"
            elif not self.config.color.enabled:
                status += " with the infrared camera only"
        if not self.config.lock.lock_on_empty_chair:
            status += ", an empty chair does not lock"
            if self._screen_on:
                status += ", screen kept on"
        if result.person_failed:
            status += ", person detection not working"
        self._on_status(status + (" (test mode)" if self.dry_run else ""))

    def _do_lock(self, reason: str) -> None:
        if self.dry_run:
            log.warning("TEST MODE: would lock now (reason: %s)", reason)
            self.notify(f"Test mode: would lock now ({reason}).")
        else:
            log.warning("Locking Windows (reason: %s)", reason)
            if not self._lock():
                log.error("Windows refused to lock")
                self.notify("Presence Watchdog could not lock Windows.")
        # Not in test mode: there, nothing locks and repeats are expected.
        if not self.dry_run and self.breaker.record_lock(self._clock()):
            seconds = self.config.lock.pause_after_lock_loop_s
            self.pause.pause(seconds)
            message = (
                f"Locked several times in a short while, so checks are paused for "
                f"{seconds / 60:.0f} minutes. Consider training your face again."
            )
            log.warning(message)
            self.notify(message)
        self._start_grace("after lock")
