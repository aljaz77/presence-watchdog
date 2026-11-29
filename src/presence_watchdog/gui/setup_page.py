"""Startup & permissions: start with Windows, shortcuts, and health checks."""

from __future__ import annotations

import asyncio
import logging
import os
import tkinter as tk
from tkinter import messagebox, ttk

from .. import diagnostics, startup
from ..cameras import grab_burst
from ..paths import PROFILE_FILE
from ..profile import KINDS
from ..startup import Autostart
from .common import STATE_COLOURS, STATE_MARKS, Page, ScrollFrame, wrapped

log = logging.getLogger("presence_watchdog.gui")

_TITLE = "Presence Watchdog"
_AUTOSTART_TEXT = {
    Autostart.OFF: "Off. After a restart your laptop is not protected until you start it.",
    Autostart.ON: "On. Protection starts when you sign in to Windows.",
    Autostart.DISABLED_BY_WINDOWS: (
        "The shortcut exists, but Windows has it switched off (Task Manager or Settings). "
        "Switch it on there."
    ),
    Autostart.OTHER_TARGET: "A shortcut exists but points elsewhere (moved folder?). Turn on again to fix it.",
}


async def _test_cameras(config, engine) -> list[diagnostics.Check]:
    results = []
    for kind in KINDS:
        rules = getattr(config, kind)
        label = "Colour camera test" if kind == "color" else "Infrared camera test"
        if not rules.enabled:
            continue
        try:
            frames = await grab_burst(kind, rules.name_contains, 3, rules.settle_s)
        except Exception as error:
            results.append(diagnostics.Check(label, diagnostics.FAIL, str(error), diagnostics.CAMERA_SETTINGS))
            continue
        faces = max(len(engine.detect(f.image, rules.detection_score)) for f in frames)
        brightness = sum(float(f.image.mean()) for f in frames) / len(frames)
        state = diagnostics.OK if faces else diagnostics.WARN
        results.append(
            diagnostics.Check(label, state, f"Pictures arrive. Faces seen: {faces}. Brightness {brightness:.0f}/255.")
        )
    return results


class SetupPage(Page):
    title = "Startup & permissions"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.scroller = ScrollFrame(self)
        self.scroller.pack(fill="both", expand=True)
        body = self.scroller.body

        def heading(text, top=14):
            ttk.Label(body, text=text, style="Head.TLabel").pack(anchor="w", pady=(app.px(top), app.px(4)))

        heading("Start with Windows", 0)
        self._autostart = tk.BooleanVar(master=self)
        self._autostart_box = ttk.Checkbutton(
            body, text="Start protection when I sign in", variable=self._autostart, command=self._toggle_autostart
        )
        self._autostart_box.pack(anchor="w")
        self._autostart_text = wrapped(body, "", "Muted.TLabel")
        self._autostart_text.pack(fill="x")
        ttk.Button(
            body, text="Open Windows startup settings",
            command=lambda: self._open(diagnostics.STARTUP_SETTINGS),
        ).pack(anchor="w", pady=app.px(4))

        heading("Shortcuts to this app")
        self._shortcuts = {}
        for place, text in (("Programs", "In the Start menu"), ("Desktop", "On the desktop")):
            variable = tk.BooleanVar(master=self)
            ttk.Checkbutton(
                body, text=text, variable=variable, command=lambda p=place: self._toggle_shortcut(p)
            ).pack(anchor="w")
            self._shortcuts[place] = variable

        heading("Permissions and health")
        wrapped(
            body,
            "No administrator rights are needed. Windows does not let a program give itself camera or "
            "notification access: use the buttons to open the right Settings page, change the switch, "
            "then check again.",
            "Muted.TLabel",
        ).pack(fill="x")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=app.px(6))
        self._recheck = ttk.Button(row, text="Check again", command=self.run_checks)
        self._recheck.pack(side="left")
        ttk.Button(row, text="Test both cameras now", command=self._camera_test).pack(
            side="left", padx=app.px(8)
        )
        self._results = ttk.Frame(body)
        self._results.pack(fill="x")
        self._tests = ttk.Frame(body)
        self._tests.pack(fill="x")

    def on_show(self) -> None:
        self.refresh_toggles()
        self.run_checks()

    def refresh_toggles(self) -> None:
        state = startup.autostart_state()
        self._autostart.set(state in (Autostart.ON, Autostart.DISABLED_BY_WINDOWS))
        self._autostart_text.configure(text=_AUTOSTART_TEXT[state])
        for place, variable in self._shortcuts.items():
            variable.set(startup.has_app_shortcut(place))

    def _toggle_autostart(self) -> None:
        wanted = self._autostart.get()
        if wanted and not PROFILE_FILE.exists():
            messagebox.showinfo(_TITLE, "Train your face first.", parent=self.app)
        elif wanted and not messagebox.askyesno(
            _TITLE,
            "From your next sign-in, protection starts by itself and CAN LOCK your laptop.\n\n"
            "Have you tried it and are you happy with it?",
            parent=self.app,
        ):
            pass
        elif not wanted and not self.app.authorize("stop protection from starting with Windows"):
            pass
        else:
            try:
                startup.set_autostart(wanted)
                log.info("Start with Windows: %s", "on" if wanted else "off")
            except Exception as error:
                messagebox.showerror(_TITLE, f"Could not change it: {error}", parent=self.app)
        self.refresh_toggles()

    def _toggle_shortcut(self, place: str) -> None:
        try:
            startup.set_app_shortcut(place, self._shortcuts[place].get())
        except Exception as error:
            messagebox.showerror(_TITLE, f"Could not change it: {error}", parent=self.app)
        self.refresh_toggles()

    def _open(self, uri: str) -> None:
        os.startfile(uri)

    def _show(self, frame: ttk.Frame, checks: list) -> None:
        for child in frame.winfo_children():
            child.destroy()
        frame.columnconfigure(2, weight=1)
        for line, check in enumerate(checks):
            pad = self.app.px(3)
            ttk.Label(
                frame, text=STATE_MARKS[check.state], foreground=STATE_COLOURS[check.state],
                font=("Segoe UI Symbol", 12), width=2,
            ).grid(row=line, column=0, sticky="n", pady=pad)
            ttk.Label(frame, text=check.name).grid(row=line, column=1, sticky="nw", padx=(0, self.app.px(12)), pady=pad)
            wrapped(frame, check.detail, "Muted.TLabel").grid(row=line, column=2, sticky="new", pady=pad)
            if check.settings_uri:
                ttk.Button(
                    frame, text="Open Settings", command=lambda u=check.settings_uri: self._open(u)
                ).grid(row=line, column=3, sticky="ne", pady=pad, padx=self.app.px(6))

    def run_checks(self) -> None:
        self._recheck.state(["disabled"])
        config = self._config_or_default()

        def work():
            return [
                diagnostics.camera_permission(),
                *asyncio.run(diagnostics.cameras(config)),
                diagnostics.lock_permitted(),
                diagnostics.notifications(),
                diagnostics.models(),
                diagnostics.face_profile(),
            ]

        def done(checks) -> None:
            self._recheck.state(["!disabled"])
            self._show(self._results, checks)

        def failed(error) -> None:
            done([diagnostics.Check("Checks", diagnostics.FAIL, str(error))])

        self.app.background(work, done, failed)

    def _config_or_default(self):
        from ..config import Config

        try:
            return self.app.saved_config()
        except Exception:
            return Config()

    def _camera_test(self) -> None:
        config = self._config_or_default()
        waiting = diagnostics.Check("Camera test", diagnostics.WARN, "Looking... the camera light will come on.")
        started = self.app.start_camera_job(
            lambda _job: asyncio.run(_test_cameras(config, self.app.engine())),
            done=lambda checks: self._show(self._tests, checks),
            failed=lambda error: self._show(
                self._tests, [diagnostics.Check("Camera test", diagnostics.FAIL, str(error))]
            ),
        )
        if started:
            self._show(self._tests, [waiting])
