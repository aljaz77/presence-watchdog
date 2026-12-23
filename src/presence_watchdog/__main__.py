"""Command line: python -m presence_watchdog <command>."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

from . import __version__
from .paths import CONFIG_FILE, LOG_FILE, PROFILE_FILE


def _setup_logging(verbose: bool) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("presence_watchdog")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    layout = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    handlers: list[logging.Handler] = [
        RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    ]
    if sys.stderr is not None:  # pythonw.exe has no console
        handlers.append(logging.StreamHandler())
    for handler in handlers:
        handler.setFormatter(layout)
        logger.addHandler(handler)


def _say(text: str) -> None:
    if sys.stdout is not None:
        print(text)


def _run(args) -> int:
    from . import winsys
    from .auth import Gate
    from .checker import CheckResult, run_check
    from .persons import PersonFinder
    from .view import RoomView
    from .config import load_config
    from .control import StatusWriter
    from .faces import FaceEngine
    from .policy import CameraReport, Verdict, describe
    from .profile import load_profile
    from .reload import Watched
    from .service import PauseControl, Service
    from .tray import TrayIcon

    _setup_logging(args.verbose)
    log = logging.getLogger("presence_watchdog")
    instance = winsys.SingleInstance()
    if not instance.acquired:
        _say("Already running. Use the tray icon, the app, or the stop command.")
        return 1
    try:
        settings = Watched(CONFIG_FILE, load_config)
        face = Watched(PROFILE_FILE, load_profile, forget_when_deleted=True)
        engine = FaceEngine()
        persons = PersonFinder()
        room = RoomView()
    except Exception as error:
        log.error("Cannot start: %s", error)
        _show_start_error(str(error))
        return 2

    stop = winsys.StopSignal()
    stop.clear()
    pause = PauseControl()
    status = StatusWriter(mode="test" if args.dry_run else "protect")

    def paused_until() -> float:
        remaining = pause.remaining()
        return round(time.time() + remaining) if remaining else 0.0

    # Test mode protects nothing, so there is nothing to guard. The settings are
    # the ones the watchdog is using, not whatever is in the file this instant.
    gate = Gate(
        lambda: (
            settings.value.app.require_windows_hello and not args.dry_run,
            settings.value.app.hello_remember_s,
        )
    )
    tray = TrayIcon(
        pause, on_quit=stop.set, gate=gate,
        on_pause_changed=lambda: status.update(paused_until=paused_until()),
    )

    def on_status(text: str) -> None:
        tray.set_status(text)
        status.update(status=text, paused_until=paused_until())

    def on_check(result, score: float) -> None:
        status.update(last_check={
            "time": round(time.time()), "verdict": result.verdict.value,
            "summary": result.summary(), "score": round(score, 2),
        })

    def new_config():
        changed, error = face.poll()
        if error:
            log.error("Could not load the new face profile, keeping the old one: %s", error)
        elif changed:
            log.info("Face profile %s", "reloaded" if face.value is not None else "deleted")
        changed, error = settings.poll()
        if error:
            log.error("Settings not applied, keeping the old ones: %s", error)
            service.notify(f"New settings were rejected: {error}")
        return settings.value if changed and not error else None

    def check():
        if face.value is None:
            off = CameraReport.unavailable()
            return CheckResult(Verdict.UNAVAILABLE, off, off, {"profile": "no face profile"})
        return asyncio.run(run_check(settings.value, engine, face.value, persons, room))

    service = Service(
        settings.value,
        check=check,
        lock=winsys.lock_workstation,
        session_locked=winsys.is_session_locked,
        remote_session=winsys.is_remote_session,
        wait=stop.wait,
        pause=pause,
        dry_run=args.dry_run,
        on_status=on_status,
        on_notice=tray.notify,
        on_check=on_check,
        new_config=new_config,
        idle_seconds=winsys.seconds_since_input,
        keep_screen_on=winsys.keep_screen_on,
        forget_view=room.reset,
    )

    def work() -> None:
        try:
            service.run()
        except BaseException:
            log.exception("The watch loop crashed")
        finally:
            tray.close()  # never leave an icon that is not watching

    log.info(
        "Started v%s%s: %s", __version__, " in TEST MODE" if args.dry_run else "", describe(settings.value)
    )
    status.update(status="Starting")
    worker = threading.Thread(target=work, name="watch", daemon=True)
    worker.start()
    tray.run()
    stop.set()
    worker.join(timeout=15)
    status.update(status="Stopped", paused_until=0.0)
    log.info("Stopped")
    return 0


def _show_start_error(message: str) -> None:
    """With pythonw.exe there is no console, so a failed start needs a dialog."""
    _say(f"Cannot start: {message}")
    if sys.stderr is None:
        import win32api
        import win32con

        win32api.MessageBox(
            0, f"Presence Watchdog is NOT running.\n\n{message}", "Presence Watchdog",
            win32con.MB_ICONWARNING,
        )


def _check(args) -> int:
    """Run checks right now and print the result. Never locks."""
    from .checker import run_check
    from .persons import PersonFinder
    from .view import RoomView
    from .config import load_config
    from .faces import FaceEngine
    from .profile import load_profile

    config = load_config(CONFIG_FILE)
    profile = load_profile(PROFILE_FILE)
    engine = FaceEngine()
    persons = PersonFinder()
    room = RoomView()
    for number in range(args.count):
        started = time.monotonic()
        result = asyncio.run(run_check(config, engine, profile, persons, room))
        _say(f"{result.summary()}   [{time.monotonic() - started:.1f}s]")
        if number + 1 < args.count:
            time.sleep(args.every)
    return 0


def _allowed(action: str) -> bool:
    """Windows Hello check for a command typed or double-clicked by the user."""
    from .auth import Gate, file_settings

    gate = Gate(file_settings(CONFIG_FILE))
    if gate.needed():
        _say("Waiting for Windows Hello...")
    answer = gate.check(action)
    if answer.message:
        _say(answer.message)
    return answer.allowed


def _enroll(_args) -> int:
    from .config import load_config
    from .enroll import run_enrolment

    config = load_config(CONFIG_FILE)
    if not _allowed("change who is recognised as you"):
        _say("Nothing was changed.")
        return 1
    return run_enrolment(config)


def _stop(_args) -> int:
    from . import control, winsys

    if not winsys.is_running():
        _say("Not running.")
        return 0
    if control.is_protecting() and not _allowed("stop protection"):
        _say("Still running.")
        return 1
    winsys.StopSignal().set()
    _say("Stop requested.")
    return 0


def _status(_args) -> int:
    from . import winsys

    _say(f"version:        {__version__}")
    _say(f"running:        {winsys.is_running()}")
    _say(f"face profile:   {'present' if PROFILE_FILE.exists() else 'missing'}")
    _say(f"session locked: {winsys.is_session_locked()}")
    _say(f"log file:       {LOG_FILE}")
    return 0


def _doctor(_args) -> int:
    """Health checks without opening a camera or showing a prompt."""
    from . import diagnostics
    from .auth import availability
    from .config import Config, load_config
    from .faces import FaceEngine
    from .paths import HOME, MODELS

    try:
        config = load_config(CONFIG_FILE)
    except Exception as error:
        _say(f"settings:       ERROR {error}")
        config = Config()
    checks = [
        diagnostics.camera_permission(),
        *asyncio.run(diagnostics.cameras(config)),
        diagnostics.lock_permitted(),
        diagnostics.models(),
        diagnostics.face_profile(),
    ]
    try:
        FaceEngine()
        checks.append(diagnostics.Check("Face models load", diagnostics.OK, "OpenCV loaded both models."))
    except Exception as error:
        checks.append(diagnostics.Check("Face models load", diagnostics.FAIL, str(error)))
    checks.append(diagnostics.Check("Windows Hello", diagnostics.OK, availability()))
    for check in checks:
        _say(f"[{check.state:4}] {check.name}: {check.detail}")
    _say(f"settings file:  {CONFIG_FILE}")
    _say(f"data folder:    {PROFILE_FILE.parent}")
    _say(f"models folder:  {MODELS}")
    _say(f"home:           {HOME}")
    return 1 if any(c.state == diagnostics.FAIL for c in checks) else 0


def _gui(_args) -> int:
    from .gui.app import run_gui

    return run_gui()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="presence_watchdog")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="watch and lock (tray icon)")
    run.add_argument("--dry-run", action="store_true", help="test mode: never actually lock")
    run.add_argument("--verbose", action="store_true", help="log every check")
    run.set_defaults(handler=_run)

    check = commands.add_parser("check", help="check now and print the verdict; never locks")
    check.add_argument("--count", type=int, default=1)
    check.add_argument("--every", type=float, default=3.0)
    check.set_defaults(handler=_check)

    commands.add_parser("gui", help="open the app window").set_defaults(handler=_gui)
    commands.add_parser("enroll", help="learn your face").set_defaults(handler=_enroll)
    commands.add_parser("stop", help="stop the running watchdog").set_defaults(handler=_stop)
    commands.add_parser("status", help="show state").set_defaults(handler=_status)
    commands.add_parser(
        "doctor", help="health checks; lists cameras but does not open them"
    ).set_defaults(handler=_doctor)

    if argv is None:
        argv = sys.argv[1:]
    if not argv and getattr(sys, "frozen", False):
        argv = ["gui"]  # double-clicking the .exe opens the app
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (FileNotFoundError, ValueError) as error:
        _say(f"Error: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
