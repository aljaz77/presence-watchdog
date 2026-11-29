"""Face training: from scratch, add to it, remove sessions, restore, delete."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from tkinter import messagebox, simpledialog, ttk

import cv2

from .. import control, winsys
from ..paths import PROFILE_BACKUP_FILE, PROFILE_FILE
from ..profile import (
    KINDS,
    add_session,
    delete_profile,
    load_profile,
    new_profile,
    remove_session,
    restore_backup,
    save_profile,
)
from ..trainer import (
    FULL_POSES,
    MIN_SAMPLES_ADDED,
    MIN_SAMPLES_NEW,
    QUICK_POSES,
    QUICK_SAMPLES,
    Cancelled,
    Update,
    capture_samples,
    consistency,
    drop_thin_cameras,
    resemblance,
)
from .common import ImageView, Page, wrapped

log = logging.getLogger("presence_watchdog.gui")

_NAMES = {"color": "colour", "infrared": "infrared"}
# While training, the running watchdog is paused. The pause expires by itself, so
# a crashed app cannot leave protection off.
_TRAINING_PAUSE_S = 600
# Many samples make it a little more likely that somebody else matches one.
_MANY_SAMPLES = 150
_TITLE = "Presence Watchdog"


class TrainingPage(Page):
    title = "Face training"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self._profile = None
        self._capturing = False
        self._paused_by_us = False
        self._pending = threading.Event()
        self._buttons = []

        columns = ttk.Frame(self)
        columns.pack(fill="both", expand=True)
        columns.columnconfigure(1, weight=1)
        columns.rowconfigure(0, weight=1)
        left = ttk.Frame(columns)
        left.grid(row=0, column=0, sticky="ns", padx=(0, app.px(14)))
        right = ttk.Frame(columns)
        right.grid(row=0, column=1, sticky="nsew")

        def button(text, command, pad=2):
            widget = ttk.Button(left, text=text, command=command)
            widget.pack(fill="x", pady=app.px(pad))
            self._buttons.append(widget)
            return widget

        self._summary = ttk.Label(left, text="", justify="left", wraplength=app.px(340))
        self._summary.pack(anchor="w", pady=(0, app.px(6)))
        self._table = ttk.Treeview(
            left, columns=("when", "label", "color", "infrared"), show="headings", height=6, selectmode="browse"
        )
        for name, heading, width in (
            ("when", "When", 112), ("label", "Name", 146), ("color", "Colour", 54), ("infrared", "IR", 36)
        ):
            self._table.heading(name, text=heading)
            self._table.column(name, width=app.px(width), stretch=False)
        self._table.pack(fill="x")
        self._remove = button("Remove selected session", self._remove_session)

        ttk.Label(left, text="Train", style="Head.TLabel").pack(anchor="w", pady=(app.px(12), app.px(2)))
        self._quick = button("Add training: quick (about 15 s)", lambda: self._start("quick"))
        self._full_add = button("Add training: full (about 40 s)", lambda: self._start("add"))
        self._scratch = button("Train from scratch (about 40 s)", lambda: self._start("new"))
        # A fixed wrap width: a self-sizing label would widen the whole column.
        ttk.Label(
            left,
            text="Add training when something changes: new glasses, another seat, evening light. "
            "Train from scratch replaces everything.",
            style="Muted.TLabel", justify="left", wraplength=app.px(340),
        ).pack(anchor="w")
        ttk.Label(left, text="Manage", style="Head.TLabel").pack(anchor="w", pady=(app.px(12), app.px(2)))
        self._restore = button("Undo last change (restore previous)", self._restore_previous)
        self._delete = button("Delete my face data", self._delete_data)

        self._instruction = wrapped(
            right, "Only you should be in view. Sit where you normally work.", "Head.TLabel"
        )
        self._instruction.pack(fill="x")
        self._preview = ImageView(right, "The preview appears here during training")
        self._preview.pack(fill="both", expand=True, pady=app.px(8))
        self._progress = ttk.Progressbar(right, maximum=1.0)
        self._progress.pack(fill="x")
        self._state = ttk.Label(right, text="")
        self._state.pack(anchor="w", pady=app.px(4))
        self._cancel = ttk.Button(right, text="Cancel", command=app.cancel_camera_job, state="disabled")
        self._cancel.pack(anchor="w")
        wrapped(
            right,
            "No pictures are saved. The profile is a list of numbers, encrypted for your Windows "
            "account. Anyone using your unlocked laptop could retrain it.",
            "Muted.TLabel",
        ).pack(fill="x", pady=(app.px(8), 0))

    # --- showing the profile ------------------------------------------------

    def on_show(self) -> None:
        if not self._capturing:
            self.refresh()

    def on_hide(self) -> None:
        if self._capturing:
            self.app.cancel_camera_job()

    def can_leave(self) -> bool:
        if not self._capturing:
            return True
        return messagebox.askyesno(_TITLE, "Stop the training that is in progress?", parent=self.app)

    def refresh(self) -> None:
        self._profile, problem = None, ""
        if PROFILE_FILE.exists():
            try:
                self._profile = load_profile(PROFILE_FILE)
            except Exception as error:
                problem = f"The face profile cannot be read: {error}"
        self._table.delete(*self._table.get_children())
        profile = self._profile
        if profile is None:
            self._summary.configure(text=problem or "Not trained yet.")
        else:
            totals = ", ".join(f"{len(profile.templates(k))} {_NAMES[k]}" for k in KINDS)
            self._summary.configure(text=f"Trained: {totals} samples")
            for session in profile.sessions:
                self._table.insert(
                    "", "end", iid=str(session.id),
                    values=(
                        session.created.replace("T", " ")[:16], session.label,
                        profile.count(session.id, "color"), profile.count(session.id, "infrared"),
                    ),
                )
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        have = self._profile is not None
        for widget in self._buttons:
            widget.state(["disabled"] if busy else ["!disabled"])
        if not busy:
            for widget in (self._quick, self._full_add, self._remove):
                widget.state(["!disabled"] if have else ["disabled"])
            if not PROFILE_BACKUP_FILE.exists():
                self._restore.state(["disabled"])
            if not (PROFILE_FILE.exists() or PROFILE_BACKUP_FILE.exists()):
                self._delete.state(["disabled"])
        self._cancel.state(["!disabled"] if busy else ["disabled"])

    # --- pausing the watchdog -----------------------------------------------

    def _pause_watchdog(self) -> None:
        if not winsys.is_running():
            return
        status = control.read_status() or {}
        if (status.get("paused_until") or 0) > time.time():
            return  # the user paused it; leave that pause alone
        self._paused_by_us = control.send_pause(_TRAINING_PAUSE_S)

    def resume_watchdog(self) -> None:
        if self._paused_by_us:
            self._paused_by_us = False
            control.send_pause(0)

    # --- capturing -------------------------------------------------------------

    def _start(self, mode: str) -> None:
        if mode == "new" and self._profile is not None:
            if not messagebox.askyesno(
                _TITLE,
                "This replaces all your current training. You can undo it afterwards. Continue?",
                parent=self.app,
            ):
                return
        if not self.app.authorize("change who is recognised as you"):
            return
        config = self.app.saved_config()
        if mode == "quick":
            poses, per_pose = QUICK_POSES, QUICK_SAMPLES
        else:
            poses, per_pose = FULL_POSES, config.app.samples_per_pose
        self._pending.clear()

        def work(job):
            def on_update(update: Update) -> None:
                if not self._pending.is_set():
                    self._pending.set()
                    self.app.post(self._draw, update, job)

            self.app.post(self._state.configure, {"text": "Loading models and opening cameras..."})
            messages: list[str] = []
            samples = asyncio.run(
                capture_samples(
                    config, self.app.engine(), poses, per_pose, on_update,
                    cancelled=job.cancel.is_set, on_message=messages.append,
                )
            )
            return samples, [m for m in messages if m.startswith("WARNING")]

        started = self.app.start_camera_job(
            work, done=lambda result: self._captured(mode, config, *result), failed=self._failed
        )
        if started:
            self._capturing = True
            self._pause_watchdog()
            self._set_busy(True)

    def _draw(self, update: Update, job) -> None:
        self._pending.clear()
        if job.cancel.is_set() or not self._capturing:
            return
        image = update.image
        width = max(self.app.px(320), min(self._preview.winfo_width() - self.app.px(20), self.app.px(640)))
        scale = width / image.shape[1]
        view = cv2.flip(cv2.resize(image, (width, int(image.shape[0] * scale))), 1)
        if update.box:
            x, y, w, h = (int(v * scale) for v in update.box)
            cv2.rectangle(view, (width - x - w, y), (width - x, y + h), (60, 170, 40), 2)
        self._preview.show(view)
        self._instruction.configure(text=f"Step {update.step} of {update.steps}: {update.pose}")
        total = update.wanted * max(len(update.taken), 1)
        done = sum(update.taken.values()) / total if total else 0
        self._progress.configure(value=(update.step - 1 + done) / update.steps)
        if update.countdown:
            text = f"Get ready... {update.countdown:.0f}"
        else:
            text = "   ".join(f"{_NAMES[k]} {v}/{update.wanted}" for k, v in update.taken.items())
        self._state.configure(text=f"{text}    {update.problem}")

    def _end_capture(self) -> None:
        self._capturing = False
        self._preview.clear()
        self._progress.configure(value=0)
        self._state.configure(text="")
        self._instruction.configure(text="Only you should be in view. Sit where you normally work.")

    def _failed(self, error) -> None:
        self._end_capture()
        self.resume_watchdog()
        self.refresh()
        if isinstance(error, Cancelled):
            self._state.configure(text="Cancelled. Nothing was changed.")
        else:
            messagebox.showerror(_TITLE, f"Training failed: {error}\n\nNothing was changed.", parent=self.app)

    def _captured(self, mode: str, config, samples: dict, warnings: list[str]) -> None:
        self._end_capture()
        # Saving may ask for Windows Hello, which must not start inside a posted
        # callback (see App.authorize), so hand over to the Tk event loop.
        self.app.after(0, self._finish, mode, config, samples, warnings)

    def _finish(self, mode: str, config, samples: dict, warnings: list[str]) -> None:
        try:
            message = self._save(mode, config, samples, warnings)
        except Exception as error:
            log.exception("Saving the training failed")
            message = f"Could not save: {error}"
        finally:
            self.resume_watchdog()
            self.refresh()
        self._state.configure(text=message)

    def _save(self, mode: str, config, samples: dict, warnings: list[str]) -> str:
        if mode == "new":
            minimum = min(MIN_SAMPLES_NEW, config.app.samples_per_pose * len(FULL_POSES))
        else:
            minimum = MIN_SAMPLES_ADDED
        thin = drop_thin_cameras(samples, minimum)
        warnings = warnings + [f"Too few {_NAMES[k]} samples, so they were left out." for k in thin]
        if not any(samples.values()):
            messagebox.showwarning(
                _TITLE, "Not enough samples, so nothing was changed. Try again with better light.",
                parent=self.app,
            )
            return "Nothing was changed."

        current = load_profile(PROFILE_FILE) if PROFILE_FILE.exists() and self._profile else None
        if current is not None:
            check = resemblance(samples, current, config)
            if not check.matches:
                scores = ", ".join(f"{_NAMES[k]} {v:.2f}" for k, v in check.medians.items()) or "no comparison"
                action = "replace your training with it" if mode == "new" else "add it to your training"
                if not messagebox.askyesno(
                    _TITLE,
                    "WARNING: this does not clearly look like the person trained so far "
                    f"(similarity: {scores}).\n\nIf this was somebody else, answer No. "
                    f"Otherwise that person would be accepted as you.\n\nStill {action}?",
                    default="no", icon="warning", parent=self.app,
                ):
                    return "Nothing was changed."
                # The person at the camera may not be the one who passed the
                # check before training started, so ask again.
                if not self.app.authorize("accept a face that does not look like yours", fresh=True):
                    return "Nothing was changed."

        missing = [k for k in KINDS if not samples[k]]
        if mode == "new" and missing:
            names = " and ".join(_NAMES[k] for k in missing)
            if not messagebox.askyesno(
                _TITLE, f"There are no {names} samples. That camera will not be used. Save anyway?",
                default="no", parent=self.app,
            ):
                return "Nothing was changed."

        if mode == "new":
            profile = new_profile(samples["color"], samples["infrared"])
        else:
            label = simpledialog.askstring(
                _TITLE, "Name this training session (for example 'with glasses'):",
                initialvalue="Added training", parent=self.app,
            )
            if label is None:
                return "Nothing was changed."
            profile = add_session(current, samples["color"], samples["infrared"], label.strip() or "Added training")
        save_profile(profile, PROFILE_FILE, PROFILE_BACKUP_FILE)
        log.info("Face training saved (%s): %s", mode, {k: len(v) for k, v in samples.items()})

        report = []
        for kind in KINDS:
            quality = consistency(samples[kind])
            if quality:
                report.append(
                    f"{_NAMES[kind]}: {len(samples[kind])} samples, they match each other "
                    f"{quality[0]:.2f} typically, {quality[1]:.2f} at worst "
                    f"({config.get(kind, 'owner_threshold'):.2f} counts as you)"
                )
        if max(len(profile.templates(k)) for k in KINDS) > _MANY_SAMPLES:
            warnings.append("The profile is getting large. Consider removing old sessions.")
        messagebox.showinfo(
            _TITLE, "Training saved.\n\n" + "\n".join(report + warnings), parent=self.app
        )
        return "Saved. A running watchdog starts using it within a few seconds."

    # --- managing -------------------------------------------------------------

    def _remove_session(self) -> None:
        selected = self._table.selection()
        if not selected:
            messagebox.showinfo(_TITLE, "Select a session in the list first.", parent=self.app)
            return
        if not messagebox.askyesno(_TITLE, "Remove this training session?", parent=self.app):
            return
        if not self.app.authorize("remove a training session"):
            return
        try:
            profile = remove_session(load_profile(PROFILE_FILE), int(selected[0]))
            save_profile(profile, PROFILE_FILE, PROFILE_BACKUP_FILE)
        except ValueError as error:
            messagebox.showinfo(_TITLE, str(error), parent=self.app)
        self.refresh()

    def _restore_previous(self) -> None:
        if messagebox.askyesno(
            _TITLE, "Go back to the training as it was before the last change?", parent=self.app
        ) and self.app.authorize("restore the earlier face training"):
            restore_backup(PROFILE_FILE, PROFILE_BACKUP_FILE)
            self.refresh()
            self._state.configure(text="Restored. Press the button again to switch back.")

    def _delete_data(self) -> None:
        if not messagebox.askyesno(
            _TITLE,
            "Permanently delete your face data, including the backup?\n\n"
            "This cannot be undone. The watchdog will be stopped, so your laptop will not be protected.",
            default="no", icon="warning", parent=self.app,
        ):
            return
        if not self.app.authorize("delete your face data"):
            return
        if not control.stop_watchdog():
            messagebox.showwarning(_TITLE, "The watchdog did not stop; nothing was deleted.", parent=self.app)
            return
        delete_profile(PROFILE_FILE, PROFILE_BACKUP_FILE)
        log.info("Face data deleted")
        self.refresh()
        self._state.configure(text="Face data deleted.")
