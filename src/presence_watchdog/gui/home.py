"""Home: is it protecting me, and start / pause / stop."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import messagebox, ttk

from .. import control, winsys
from ..paths import PROFILE_FILE
from ..policy import Verdict
from .common import AMBER, GREEN, GREY, RED, VERDICT_TEXT, Page, wrapped


def describe_state(running: bool, status: dict | None, now: float) -> tuple[str, str, str]:
    """(headline, explanation, colour). Never claims protection it cannot see."""
    if not running:
        return "Not protecting", "The watchdog is stopped.", RED
    if not status or status.get("status") in (None, "Starting", "Stopped"):
        return "Starting", "Waiting for the watchdog to report.", GREY
    test = status.get("mode") == "test"
    text = status["status"]
    if text.startswith("NOT PROTECTING"):
        return "Not protecting", text.split(":", 1)[-1].strip().capitalize() + ".", RED
    paused_until = status.get("paused_until") or 0
    if paused_until > now:
        minutes = max(1, round((paused_until - now) / 60))
        return "Paused", f"Not checking for about {minutes} more minute(s).", AMBER
    if test:
        return "Test mode", f"{text}. It never locks in test mode.", AMBER
    if text.startswith("Watching with one camera"):
        return "Protecting", text.split(":", 1)[-1].strip().capitalize() + ". Checking with the other one.", AMBER
    if "an empty chair does not lock" in text:
        return "Protecting", f"{text}. It will lock Windows when it sees somebody else.", AMBER
    if text.startswith("Watching"):
        return "Protecting", f"{text}. It will lock Windows when you are not there.", GREEN
    if text.startswith("Waiting"):
        return "Protecting", "Short quiet time after start or unlock.", GREEN
    return "On hold", text + ".", AMBER


class HomePage(Page):
    title = "Home"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        card = ttk.Frame(self, padding=app.px(14), relief="solid", borderwidth=1)
        card.pack(fill="x")
        self._dot = tk.Canvas(card, width=app.px(34), height=app.px(34), highlightthickness=0)
        self._dot.pack(side="left", padx=(0, app.px(14)))
        self._circle = self._dot.create_oval(4, 4, app.px(30), app.px(30), fill=GREY, outline="")
        texts = ttk.Frame(card)
        texts.pack(side="left", fill="x", expand=True)
        self._headline = ttk.Label(texts, text="", style="Big.TLabel")
        self._headline.pack(anchor="w")
        self._explanation = wrapped(texts)
        self._explanation.pack(fill="x")

        row = ttk.Frame(self)
        row.pack(fill="x", pady=(app.px(14), 0))
        self._protect = ttk.Button(row, text="Start protection", command=lambda: self._start(False))
        self._test = ttk.Button(row, text="Start test mode (never locks)", command=lambda: self._start(True))
        self._stop = ttk.Button(row, text="Stop", command=self._stop_clicked)
        for button in (self._protect, self._test, self._stop):
            button.pack(side="left", padx=(0, app.px(8)), ipady=app.px(4), ipadx=app.px(6))

        row = ttk.Frame(self)
        row.pack(fill="x", pady=(app.px(8), 0))
        self._pause_buttons = []
        for label, seconds in (("Pause 15 min", 900), ("Pause 1 hour", 3600), ("Resume", 0)):
            button = ttk.Button(row, text=label, command=lambda s=seconds: self._pause(s))
            button.pack(side="left", padx=(0, app.px(8)))
            self._pause_buttons.append(button)

        self._warning = ttk.Frame(self)
        wrapped(self._warning, "Your face is not trained yet. The watchdog cannot start without it.").pack(fill="x")
        ttk.Button(self._warning, text="Go to Face training", command=lambda: app.show("training")).pack(anchor="w")

        ttk.Label(self, text="Last check by the watchdog", style="Head.TLabel").pack(
            anchor="w", pady=(app.px(22), app.px(4))
        )
        self._verdict = ttk.Label(self, text="No check yet")
        self._verdict.pack(anchor="w")
        meter = ttk.Frame(self)
        meter.pack(fill="x", pady=app.px(4))
        ttk.Label(meter, text="How close to locking").pack(side="left")
        self._score = ttk.Progressbar(meter, length=app.px(260), maximum=1.0)
        self._score.pack(side="left", padx=app.px(8))
        self._detail = wrapped(self, "", "Muted.TLabel")
        self._detail.pack(fill="x")

        wrapped(
            self,
            "Closing this window does not stop protection. The shield icon next to the clock "
            "opens this window again (left click) or shows a short menu (right click).",
            "Muted.TLabel",
        ).pack(fill="x", side="bottom")
        self._busy = False

    def on_show(self) -> None:
        self.tick()

    def tick(self) -> None:
        running = winsys.is_running()
        status = control.read_status() if running else None
        headline, explanation, colour = describe_state(running, status, time.time())
        if self._busy:
            explanation = "Working..."
        self._headline.configure(text=headline)
        self._explanation.configure(text=explanation)
        self._dot.itemconfigure(self._circle, fill=colour)

        trained = PROFILE_FILE.exists()
        if trained:
            self._warning.pack_forget()
        else:
            self._warning.pack(fill="x", pady=(self.app.px(14), 0))
        mode = (status or {}).get("mode")

        def enable(button, on: bool) -> None:
            button.state(["!disabled"] if on and not self._busy else ["disabled"])

        enable(self._protect, trained and not (running and mode == "protect"))
        enable(self._test, trained and not (running and mode == "test"))
        enable(self._stop, running)
        for button in self._pause_buttons:
            enable(button, running)

        last = (status or {}).get("last_check")
        if last:
            age = max(0, int(time.time() - last["time"]))
            words = VERDICT_TEXT.get(Verdict(last["verdict"]), last["verdict"])
            self._verdict.configure(text=f"{words}  ({age} s ago)")
            self._score.configure(value=last["score"])
            self._detail.configure(text=last["summary"])
        else:
            self._verdict.configure(text="No check yet" if running else "The watchdog is not running")
            self._score.configure(value=0)
            self._detail.configure(text="")

    def _run(self, work) -> None:
        self._busy = True
        self.tick()

        def done(message) -> None:
            self._busy = False
            self.tick()
            if message:
                messagebox.showwarning("Presence Watchdog", message, parent=self.app)

        def failed(error) -> None:
            done(f"{type(error).__name__}: {error}")

        self.app.background(work, done, failed)

    def _start(self, test_mode: bool) -> None:
        if test_mode and control.is_protecting():
            if not self.app.authorize("switch to test mode, which never locks"):
                return

        def work():
            if not control.stop_watchdog():
                return "The running watchdog did not stop, so nothing was changed."
            control.start_watchdog(test_mode)
            end = time.monotonic() + 20
            while time.monotonic() < end:
                if winsys.is_running():
                    return ""
                time.sleep(0.3)
            return "The watchdog did not start. See the Log page."

        self._run(work)

    def _stop_clicked(self) -> None:
        if control.is_protecting() and not self.app.authorize("stop protection"):
            return
        self._run(lambda: "" if control.stop_watchdog() else "The watchdog did not stop.")

    def _pause(self, seconds: int) -> None:
        if seconds and control.is_protecting() and not self.app.authorize("pause protection"):
            return
        if not control.send_pause(seconds):
            messagebox.showwarning("Presence Watchdog", "The watchdog is not running.", parent=self.app)
        self.app.after(300, self.tick)
