"""Main window: navigation, background jobs, and the one-camera-job rule.

Tk may only be used from the main thread. Worker threads hand results back with
App.post(function, *arguments), which the main thread runs shortly after.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import queue
import threading
import tkinter as tk
from logging.handlers import RotatingFileHandler
from tkinter import messagebox, ttk

import win32con
import win32gui

from .. import __version__, winsys
from ..auth import Gate, file_settings
from ..cameras import COLOR, INFRARED, list_cameras
from ..config import Config, load_config, save_config
from ..faces import FaceEngine
from ..paths import CONFIG_FILE, ICON, INSTANCE, LOG_FILE, PROFILE_FILE
from .common import GREEN, MUTED
from .home import HomePage
from .live import LivePage
from .logpage import LogPage
from .settings import SettingsPage
from .setup_page import SetupPage
from .training import TrainingPage

TITLE = "Presence Watchdog"
_GUI_MUTEX = f"Local\\PresenceWatchdog.Gui{INSTANCE}"

log = logging.getLogger("presence_watchdog.gui")


def colour_only_suggested(found: dict[str, list]) -> bool:
    """A colour camera but no infrared one (from cameras.list_cameras)."""
    return bool(found.get(COLOR)) and not found.get(INFRARED)


class CameraJob:
    def __init__(self):
        self.cancel = threading.Event()
        self.thread: threading.Thread | None = None


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        try:
            self.iconbitmap(default=str(ICON))
        except tk.TclError:
            pass  # keep Tk's own icon
        self._scale = max(1.0, self.winfo_fpixels("1i") / 96.0)
        width = min(self.px(1060), self.winfo_screenwidth() - self.px(40))
        height = min(self.px(720), self.winfo_screenheight() - self.px(80))
        self.geometry(f"{width}x{height}")
        self.minsize(min(self.px(900), width), min(self.px(560), height))
        self._queue: queue.Queue = queue.Queue()
        self._closing = False
        self.camera_job: CameraJob | None = None
        self.gate = Gate(file_settings(CONFIG_FILE))
        self.verifying = False  # a Windows Hello prompt is open
        # One long-lived variable. A short-lived one could be freed by Python on a
        # worker thread, and Tk objects must only be touched by the main thread.
        self._prompt_closed = tk.BooleanVar(master=self, value=False)
        self._engine: FaceEngine | None = None
        self._style()

        sidebar = ttk.Frame(self, padding=self.px(10), style="Side.TFrame")
        sidebar.pack(side="left", fill="y")
        self._content = ttk.Frame(self)
        self._content.pack(side="left", fill="both", expand=True)
        self._current = None
        self.pages = {}
        self._nav = {}
        for key, label, page_class in (
            ("home", "Home", HomePage),
            ("training", "Face training", TrainingPage),
            ("live", "Live view", LivePage),
            ("settings", "Settings", SettingsPage),
            ("setup", "Startup && permissions", SetupPage),
            ("log", "Log", LogPage),
        ):
            self.pages[key] = page_class(self._content, self)
            button = ttk.Button(
                sidebar, text=label.replace("&&", "&"), style="Nav.TButton",
                command=lambda k=key: self.show(k),
            )
            button.pack(fill="x", pady=self.px(2))
            self._nav[key] = button
        ttk.Label(sidebar, text=f"v{__version__}", style="Side.TLabel").pack(side="bottom", anchor="w")

        # By default the wheel changes the value of number boxes and drop-downs,
        # so scrolling a page could silently change a setting. It only scrolls.
        for widget_class in ("TSpinbox", "TCombobox"):
            self.unbind_class(widget_class, "<MouseWheel>")
        self.bind_all("<MouseWheel>", self._wheel)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.show("home")
        self.after(30, self._drain)
        self.after(1000, self._tick)
        self.after(300, self._first_start_without_infrared)

    def px(self, value: float) -> int:
        return int(round(value * self._scale))

    def _style(self) -> None:
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        self.option_add("*TCombobox*Listbox.font", "{Segoe UI} 10")
        style.configure(".", font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 17))
        style.configure("Head.TLabel", font=("Segoe UI Semibold", 12))
        style.configure("Big.TLabel", font=("Segoe UI Semibold", 20))
        style.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Good.TLabel", foreground=GREEN)
        style.configure("Preview.TLabel", background="#202124", foreground="#e8eaed", padding=self.px(8))
        style.configure("Side.TFrame", background="#eceff1")
        style.configure("Side.TLabel", background="#eceff1", foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Nav.TButton", width=22, anchor="w", padding=(self.px(8), self.px(6)))
        style.configure("Treeview", rowheight=self.px(24))

    # --- pages ---------------------------------------------------------------

    def show(self, key: str) -> None:
        page = self.pages[key]
        if page is self._current or self.verifying:
            return
        if self._current is not None:
            if not self._current.can_leave():
                return
            self._current.on_hide()
            self._current.pack_forget()
        self._current = page
        page.pack(fill="both", expand=True)
        for name, button in self._nav.items():
            button.state(["pressed"] if name == key else ["!pressed"])
        page.on_show()

    def _wheel(self, event) -> None:
        scroll = getattr(self._current, "scroller", None)
        if scroll is not None and isinstance(event.widget, tk.Misc):
            if str(event.widget).startswith(str(scroll)):
                scroll.scroll(event)

    def _tick(self) -> None:
        if self._closing:
            return
        try:
            self._current.tick()
        finally:
            self.after(1000, self._tick)

    # --- Windows Hello ----------------------------------------------------------

    def authorize(self, action: str, fresh: bool = False) -> bool:
        """May the user do this? Asks Windows Hello if the settings say so.

        Call only from a button handler or an `after` callback, never from a
        posted callback. The window keeps redrawing while the prompt is open.
        """
        if self.verifying:
            return False
        if not self.gate.needed(fresh):
            return True
        self.verifying = True
        answers: list = []
        thread = threading.Thread(
            target=lambda: answers.append(self.gate.check(action, fresh)), daemon=True
        )
        self._prompt_closed.set(False)

        def poll() -> None:
            if thread.is_alive():
                self.after(50, poll)
            else:
                self._prompt_closed.set(True)

        thread.start()
        self.after(50, poll)
        try:
            self.wait_variable(self._prompt_closed)
        finally:
            self.verifying = False
        if not answers:
            messagebox.showwarning(TITLE, "The Windows Hello check failed. Nothing was changed.", parent=self)
            return False
        answer = answers[0]
        if answer.message:
            text = answer.message if answer.allowed else f"{answer.message}\n\nNothing was changed."
            messagebox.showwarning(TITLE, text, parent=self)
        return answer.allowed

    # --- background work ------------------------------------------------------

    def post(self, function, *arguments) -> None:
        """Run function(*arguments) on the main thread. Safe from any thread."""
        self._queue.put((function, arguments))

    def _drain(self) -> None:
        if self._closing:
            return
        try:
            for _ in range(100):
                function, arguments = self._queue.get_nowait()
                try:
                    function(*arguments)
                except Exception:
                    self.report_callback_exception(*__import__("sys").exc_info())
        except queue.Empty:
            pass
        self.after(30, self._drain)

    def background(self, work, done=None, failed=None) -> threading.Thread:
        """Run work() on a thread; then done(result) or failed(error) here."""

        def run() -> None:
            try:
                result = work()
            except BaseException as error:  # includes Cancelled
                log.info("Background task ended: %r", error)
                self.post(failed or self._show_error, error)
            else:
                if done:
                    self.post(done, result)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread

    def _show_error(self, error) -> None:
        messagebox.showerror(TITLE, f"{type(error).__name__}: {error}", parent=self)

    def start_camera_job(self, work, done=None, failed=None) -> bool:
        """work(job) uses the cameras. Only one such job runs at a time."""
        if self.camera_job is not None:
            messagebox.showinfo(
                TITLE, "The cameras are still busy with another task. Try again in a moment.", parent=self
            )
            return False
        job = CameraJob()
        self.camera_job = job

        def finish(callback, value) -> None:
            if self.camera_job is job:
                self.camera_job = None
            if callback:
                callback(value)

        job.thread = self.background(
            lambda: work(job),
            done=lambda result: finish(done, result),
            failed=lambda error: finish(failed or self._show_error, error),
        )
        return True

    def cancel_camera_job(self) -> None:
        if self.camera_job is not None:
            self.camera_job.cancel.set()

    def engine(self) -> FaceEngine:
        """Loaded on first use; only call from within a camera job."""
        if self._engine is None:
            self._engine = FaceEngine()
        return self._engine

    # --- first start ----------------------------------------------------------

    def _first_start_without_infrared(self) -> None:
        """On a fresh install on a PC with no infrared camera, offer colour only.

        Only before anything was saved: there are no settings to protect yet, so
        no Windows Hello check. Later the switch is in Settings (D28).
        """
        if CONFIG_FILE.exists() or PROFILE_FILE.exists():
            return

        def work():
            return asyncio.run(list_cameras())

        def done(found) -> None:
            if not colour_only_suggested(found) or CONFIG_FILE.exists():
                return
            if messagebox.askyesno(
                TITLE,
                "This PC has a colour camera but no infrared (Windows Hello face) camera.\n\n"
                "Use the colour camera only? Without infrared, a photo of you on a phone or "
                "screen is not recognised as a photo.\n\nYou can change this later in Settings.",
                parent=self,
            ):
                config = Config()
                config.infrared.enabled = False
                CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
                save_config(config, CONFIG_FILE)
                log.info("First start: colour camera only")

        self.background(work, done, lambda error: log.info("Camera listing failed: %r", error))

    # --- shared ---------------------------------------------------------------

    def saved_config(self) -> Config:
        return load_config(CONFIG_FILE)

    def report_callback_exception(self, kind, value, trace) -> None:
        log.error("Error in the app", exc_info=(kind, value, trace))
        messagebox.showerror(TITLE, f"{kind.__name__}: {value}", parent=self)

    def close(self) -> None:
        if self.verifying:
            return  # answer or cancel the Windows Hello prompt first
        if self._current is not None and not self._current.can_leave():
            return
        if self._current is not None:
            self._current.on_hide()  # lets pages stop cameras and resume the watchdog
        job = self.camera_job
        self.cancel_camera_job()
        if job and job.thread:
            job.thread.join(timeout=5)
        self.pages["training"].resume_watchdog()
        self._closing = True
        self.destroy()


def _bring_existing_to_front() -> None:
    window = win32gui.FindWindow("TkTopLevel", TITLE)
    if window:
        try:
            win32gui.ShowWindow(window, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(window)
        except win32gui.error:
            pass  # Windows may refuse to move focus; the window is still there


def _setup_logging() -> None:
    # A separate file: two processes must not rotate the same log.
    path = LOG_FILE.with_name("app.log")
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=500_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    parent = logging.getLogger("presence_watchdog")  # includes Windows Hello results
    parent.addHandler(handler)
    parent.setLevel(logging.INFO)


def run_gui() -> int:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on scaled screens
    except (AttributeError, OSError):
        pass
    instance = winsys.SingleInstance(_GUI_MUTEX)
    if not instance.acquired:
        _bring_existing_to_front()
        return 0
    _setup_logging()
    try:
        App().mainloop()
    except Exception as error:
        log.exception("The app could not run")
        ctypes.windll.user32.MessageBoxW(0, f"Presence Watchdog app error:\n\n{error}", TITLE, 0x30)
        return 2
    finally:
        instance.release()
    return 0
