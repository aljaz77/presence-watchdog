"""The watchdog's log."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from ..paths import LOG_FILE
from .common import Page

_LINES = 500
_TAIL_BYTES = 200_000


def read_tail(path, important_only: bool = False) -> str:
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - _TAIL_BYTES))
            lines = handle.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    if important_only:
        lines = [
            line for line in lines
            if any(word in line for word in (" WARNING ", " ERROR ", " Started ", " Stopped"))
        ]
    return "\n".join(lines[-_LINES:])


class LogPage(Page):
    title = "Log"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        row = ttk.Frame(self)
        row.pack(fill="x", pady=(0, app.px(6)))
        self._important = tk.BooleanVar(master=self, value=False)
        ttk.Checkbutton(
            row, text="Only locks, warnings, starts and stops", variable=self._important,
            command=lambda: self.refresh(force=True),
        ).pack(side="left")
        ttk.Button(row, text="Clear log", command=self._clear).pack(side="right")
        ttk.Button(row, text="Open log folder", command=self._open_folder).pack(side="right", padx=app.px(6))
        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        self._text = tk.Text(frame, wrap="none", font=("Consolas", 9), state="disabled")
        vertical = ttk.Scrollbar(frame, orient="vertical", command=self._text.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=self._text.xview)
        self._text.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        vertical.pack(side="right", fill="y")
        horizontal.pack(side="bottom", fill="x")
        self._text.pack(side="left", fill="both", expand=True)
        self._shown = None

    def on_show(self) -> None:
        self.refresh(force=True)

    def tick(self) -> None:
        self.refresh()

    def refresh(self, force: bool = False) -> None:
        content = read_tail(LOG_FILE, self._important.get()) or "Nothing logged yet."
        if content == self._shown and not force:
            return
        # Follow new entries only if the user is already looking at the end.
        at_end = force or self._text.yview()[1] > 0.999
        position = self._text.yview()[0]
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.insert("1.0", content)
        self._text.configure(state="disabled")
        if at_end:
            self._text.see("end")
        else:
            self._text.yview_moveto(position)
        self._shown = content

    def _open_folder(self) -> None:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        os.startfile(LOG_FILE.parent)

    def _clear(self) -> None:
        if not messagebox.askyesno(
            "Presence Watchdog", "Permanently clear the watchdog log?", default="no", parent=self.app
        ) or not self.app.authorize("clear the watchdog log"):
            return
        try:
            if LOG_FILE.exists():
                os.truncate(LOG_FILE, 0)
            for number in range(1, 4):
                LOG_FILE.with_name(f"{LOG_FILE.name}.{number}").unlink(missing_ok=True)
        except OSError as error:
            messagebox.showerror("Presence Watchdog", f"Could not clear it: {error}", parent=self.app)
        self.refresh(force=True)
