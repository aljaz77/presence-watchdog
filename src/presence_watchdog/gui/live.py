"""Live view: see what both cameras see and how each face is judged."""

from __future__ import annotations

import asyncio
import threading
from tkinter import messagebox, ttk

from ..liveview import LiveFrame, run_live_view
from ..paths import PROFILE_FILE
from ..profile import KINDS, load_profile
from .common import VERDICT_TEXT, ImageView, Page, wrapped

_NAMES = {"color": "Colour camera", "infrared": "Infrared camera"}


class LivePage(Page):
    title = "Live view"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        wrapped(
            self,
            "Shows how each face is judged with your saved settings. Use it to tune them. "
            "This view never locks, and pictures are not saved. (A running watchdog still "
            "works as usual.)",
            "Muted.TLabel",
        ).pack(fill="x")
        row = ttk.Frame(self)
        row.pack(fill="x", pady=app.px(8))
        self._start = ttk.Button(row, text="Start camera view", command=self._begin)
        self._start.pack(side="left")
        self._stop = ttk.Button(row, text="Stop", command=app.cancel_camera_job, state="disabled")
        self._stop.pack(side="left", padx=app.px(8))
        ttk.Button(row, text="Reset ranges", command=self._reset_ranges).pack(side="left")
        self._verdict = ttk.Label(self, text="", style="Head.TLabel")
        self._verdict.pack(anchor="w", pady=(0, app.px(6)))

        grid = ttk.Frame(self)
        grid.pack(fill="both", expand=True)
        self._views, self._texts = {}, {}
        for column, kind in enumerate(KINDS):
            grid.columnconfigure(column, weight=1, uniform="camera")
            ttk.Label(grid, text=_NAMES[kind], style="Head.TLabel").grid(row=0, column=column, sticky="w")
            view = ImageView(grid, "Camera off")
            view.grid(row=1, column=column, sticky="nsew", padx=(0, app.px(8)))
            text = ttk.Label(grid, text="", justify="left", font=("Consolas", 9))
            text.grid(row=2, column=column, sticky="nw", pady=app.px(6))
            self._views[kind], self._texts[kind] = view, text
        self._ranges: dict[str, tuple[float, float]] = {}
        self._pending = threading.Event()
        self._running = False

    def _reset_ranges(self) -> None:
        self._ranges.clear()

    def _begin(self) -> None:
        if not PROFILE_FILE.exists():
            messagebox.showinfo("Presence Watchdog", "Train your face first.", parent=self.app)
            return
        config = self.app.saved_config()
        width = max(self.app.px(320), min(self.app.px(520), (self.winfo_width() - self.app.px(60)) // 2))
        self._reset_ranges()
        self._pending.clear()

        def work(job):
            profile = load_profile(PROFILE_FILE)

            def on_frame(frame: LiveFrame) -> None:
                if not self._pending.is_set():  # drop frames the screen cannot keep up with
                    self._pending.set()
                    self.app.post(self._draw, frame, job)

            asyncio.run(
                run_live_view(config, self.app.engine(), profile, on_frame, job.cancel.is_set, width)
            )

        if self.app.start_camera_job(work, done=lambda _r: self._ended(), failed=self._failed):
            self._running = True
            self._start.state(["disabled"])
            self._stop.state(["!disabled"])
            self._verdict.configure(text="Opening cameras...")

    def _draw(self, frame: LiveFrame, job) -> None:
        self._pending.clear()
        if job.cancel.is_set() or not self._running:
            return
        self._verdict.configure(text="Decision right now: " + VERDICT_TEXT[frame.verdict])
        for kind in KINDS:
            camera = frame.cameras[kind]
            if camera.image is not None:
                self._views[kind].show(camera.image)
            elif camera.problem:
                self._views[kind].clear(camera.problem)
            lines = [camera.problem] if camera.problem else []
            for face in camera.faces:
                lines.append(
                    f"{face.label:12s} similarity {face.similarity:5.2f}  "
                    f"head turn {face.head_turn:4.2f}  size {face.width:4.2f}"
                )
            if len(camera.faces) == 1:
                value = camera.faces[0].similarity
                low, high = self._ranges.get(kind, (value, value))
                self._ranges[kind] = (min(low, value), max(high, value))
            if kind in self._ranges:
                low, high = self._ranges[kind]
                lines.append(f"one-face similarity range: {low:.2f} to {high:.2f}")
            self._texts[kind].configure(text="\n".join(lines))

    def _ended(self) -> None:
        self._running = False
        self._start.state(["!disabled"])
        self._stop.state(["disabled"])
        self._verdict.configure(text="")
        for kind in KINDS:
            self._views[kind].clear()

    def _failed(self, error) -> None:
        self._ended()
        messagebox.showerror("Presence Watchdog", f"Camera view stopped: {error}", parent=self.app)

    def on_hide(self) -> None:
        if self._running:
            self.app.cancel_camera_job()
            self._ended()
