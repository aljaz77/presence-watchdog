"""Shared widgets, colours and plain-language texts for the GUI."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import cv2
import numpy as np

from ..policy import Verdict

GREEN, AMBER, RED, GREY = "#1e7d32", "#b26a00", "#b3261e", "#5f6368"
MUTED = "#5f6368"
STATE_COLOURS = {"ok": GREEN, "warn": AMBER, "fail": RED}
STATE_MARKS = {"ok": "✔", "warn": "!", "fail": "✖"}

VERDICT_TEXT = {
    Verdict.OWNER: "You are there",
    Verdict.OWNER_WITH_OTHERS: "You are there, with someone else",
    Verdict.NOBODY: "Nobody there",
    Verdict.STRANGER: "Someone else",
    Verdict.UNCERTAIN: "A face, but unclear who",
    Verdict.SPOOF: "Looks like a picture of you (no face in infrared)",
    Verdict.UNAVAILABLE: "Cameras unavailable",
}


class ImageView(ttk.Label):
    """Shows BGR pictures held in memory. No files, no extra library."""

    def __init__(self, parent, placeholder: str):
        super().__init__(parent, text=placeholder, anchor="center", justify="center", style="Preview.TLabel")
        self._placeholder = placeholder
        self._photo = None

    def show(self, image: np.ndarray) -> None:
        ok, encoded = cv2.imencode(".ppm", image)
        if not ok:
            return
        self._photo = tk.PhotoImage(master=self, data=encoded.tobytes(), format="PPM")
        self.configure(image=self._photo, text="")

    def clear(self, text: str = "") -> None:
        self._photo = None
        self.configure(image="", text=text or self._placeholder)


class ScrollFrame(ttk.Frame):
    """A frame with a vertical scrollbar. Put widgets into `.body`."""

    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.body = ttk.Frame(self.canvas)
        window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.body.bind(
            "<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))

    def scroll(self, event) -> None:
        if self.body.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-event.delta / 120) * 3, "units")

    def to_top(self) -> None:
        self.canvas.yview_moveto(0)


class Page(ttk.Frame):
    """One screen of the app. `app` gives access to shared services."""

    title = ""

    def __init__(self, parent, app):
        super().__init__(parent, padding=app.px(18))
        self.app = app
        ttk.Label(self, text=self.title, style="Title.TLabel").pack(anchor="w", pady=(0, app.px(10)))

    def on_show(self) -> None:
        pass

    def on_hide(self) -> None:
        pass

    def can_leave(self) -> bool:
        return True

    def tick(self) -> None:
        """Called about once a second while visible."""


def wrapped(parent, text: str = "", style: str = "TLabel", **options) -> ttk.Label:
    """A label whose text wraps to the width it is given."""
    label = ttk.Label(parent, text=text, style=style, justify="left", **options)
    label.bind("<Configure>", lambda e: label.configure(wraplength=max(e.width - 4, 100)))
    return label
