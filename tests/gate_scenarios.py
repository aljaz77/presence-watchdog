"""Run by test_auth.py in an isolated environment. Not a test module by itself.

Uses the real app window (hidden) and a fake Windows Hello. Actions that cannot
be redirected to the temporary folder (watchdog process, autostart, cameras) are
replaced with recorders.
"""

import os
import sys
import threading
import time
from pathlib import Path

if not os.environ.get("PRESENCE_WATCHDOG_INSTANCE", "").startswith(".gatetest"):
    sys.exit("Refusing to run outside the isolated test environment (see test_auth.py).")

import unittest
from unittest import mock
from tkinter import messagebox

import numpy as np

from presence_watchdog import __main__ as cli
from presence_watchdog import control, startup, winsys
from presence_watchdog.config import Config, load_config, save_config
from presence_watchdog.gui import app as gui
from presence_watchdog.paths import CONFIG_FILE, LOG_FILE, PROFILE_BACKUP_FILE, PROFILE_FILE
from presence_watchdog.profile import add_session, load_profile, new_profile, save_profile
from presence_watchdog.tray import _OPEN_APP, _PAUSE_15, _PAUSE_60, _QUIT, _RESUME, TrayIcon


def vectors(seed, count):
    values = np.random.default_rng(seed).normal(size=(count, 128)).astype(np.float32)
    values /= np.linalg.norm(values, axis=1, keepdims=True)
    return list(values)


class Hello:
    def __init__(self):
        self.answer, self.prompts, self.during = "VERIFIED", [], None

    def __call__(self, message):
        self.prompts.append(message)
        if self.during:
            self.during()
        return self.answer


class AppGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.window = gui.App()
        cls.window.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.window.destroy()

    def setUp(self):
        save_config(Config(), CONFIG_FILE)
        save_profile(new_profile(vectors(1, 10), vectors(2, 10)), PROFILE_FILE)
        save_profile(
            add_session(load_profile(PROFILE_FILE), vectors(3, 5), [], "second"),
            PROFILE_FILE, PROFILE_BACKUP_FILE,
        )
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        LOG_FILE.write_text("one line\n", encoding="utf-8")
        self.hello = Hello()
        self.window.gate = gui.Gate(gui.file_settings(CONFIG_FILE), verify=self.hello)
        self.protecting = True
        self.calls = []
        self.dialogs = []

        def record(name, result=True):
            return lambda *a, **k: self.calls.append((name, a)) or result

        for target, name, replacement in (
            (control, "is_protecting", lambda: self.protecting),
            (control, "stop_watchdog", record("stop")),
            (control, "start_watchdog", record("start")),
            (control, "send_pause", record("pause")),
            (startup, "set_autostart", record("autostart")),
            (startup, "autostart_state", lambda: startup.Autostart.ON),
            (startup, "has_app_shortcut", lambda *_: False),
            (self.window, "start_camera_job", record("camera")),
            # Run the Home page's background work immediately, without waiting.
            (self.window.pages["home"], "_run", record("home-run")),
        ):
            patcher = mock.patch.object(target, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, result in (
            ("askyesno", True), ("askyesnocancel", True), ("showinfo", "ok"),
            ("showwarning", "ok"), ("showerror", "ok"),
        ):
            patcher = mock.patch.object(
                messagebox, name,
                lambda *a, _n=name, _r=result, **k: self.dialogs.append((_n, a[1])) or _r,
            )
            patcher.start()
            self.addCleanup(patcher.stop)

    def names(self):
        return [name for name, _ in self.calls]

    def both(self, action, happened):
        """Cancelled: nothing happens. Approved: it happens."""
        self.hello.answer = "CANCELED"
        action()
        self.assertEqual(len(self.hello.prompts), 1, "no Hello prompt")
        self.assertFalse(happened(), "happened although Hello was cancelled")
        self.hello.answer = "VERIFIED"
        action()
        self.assertEqual(len(self.hello.prompts), 2)
        self.assertTrue(happened(), "did not happen although Hello approved")

    def page(self, key):
        return self.window.pages[key]

    def test_stop(self):
        self.both(self.page("home")._stop_clicked, lambda: "home-run" in self.names())

    def test_pause_asks_but_resume_does_not(self):
        self.both(lambda: self.page("home")._pause(900), lambda: "pause" in self.names())
        self.calls.clear()
        self.window.gate = gui.Gate(gui.file_settings(CONFIG_FILE), verify=self.hello)
        before = len(self.hello.prompts)
        self.page("home")._pause(0)
        self.assertEqual((len(self.hello.prompts), self.names()), (before, ["pause"]))

    def test_switching_to_test_mode(self):
        self.both(lambda: self.page("home")._start(True), lambda: "home-run" in self.names())

    def test_nothing_to_guard_in_test_mode(self):
        self.protecting = False
        self.page("home")._stop_clicked()
        self.page("home")._pause(900)
        self.assertEqual(self.hello.prompts, [])
        self.assertEqual(self.names(), ["home-run", "pause"])

    def test_saving_settings_including_switching_the_check_off(self):
        page = self.page("settings")
        page.reload()

        def save():
            page._variables[("app", "require_windows_hello")].set(False)
            page.save()

        self.both(save, lambda: not load_config(CONFIG_FILE).app.require_windows_hello)
        # Now that it is off, no more prompts.
        before = len(self.hello.prompts)
        page._variables[("lock", "checks_nobody")].set("9")
        self.assertTrue(page.save())
        self.assertEqual(len(self.hello.prompts), before)

    def test_training(self):
        page = self.page("training")
        page.refresh()
        with mock.patch.object(page, "_pause_watchdog", lambda: None), \
                mock.patch.object(page, "_set_busy", lambda _busy: None):
            for mode in ("quick", "add", "new"):
                self.calls.clear()
                self.hello.prompts.clear()
                self.window.gate = gui.Gate(gui.file_settings(CONFIG_FILE), verify=self.hello)
                self.both(lambda: page._start(mode), lambda: "camera" in self.names())
        page._capturing = False

    def test_remove_session(self):
        page = self.page("training")
        page.refresh()
        page._table.selection_set("2")

        def remove():
            if page._table.exists("2"):
                page._table.selection_set("2")
            page._remove_session()

        self.both(remove, lambda: len(load_profile(PROFILE_FILE).sessions) == 1)

    def test_restore(self):
        page = self.page("training")
        self.both(page._restore_previous, lambda: len(load_profile(PROFILE_FILE).sessions) == 1)

    def test_delete_face_data(self):
        page = self.page("training")
        self.both(page._delete_data, lambda: not PROFILE_FILE.exists() and "stop" in self.names())

    def test_a_face_that_does_not_match_needs_a_new_check(self):
        page = self.page("training")
        page.refresh()
        self.assertTrue(self.window.authorize("start training"))  # now remembered
        before = PROFILE_FILE.read_bytes()
        self.hello.answer = "CANCELED"
        samples = {"color": vectors(50, 10), "infrared": vectors(51, 10)}
        message = page._save("add", Config(), samples, [])
        self.assertEqual((message, len(self.hello.prompts)), ("Nothing was changed.", 2))
        self.assertEqual(PROFILE_FILE.read_bytes(), before)

    def test_turning_off_start_with_windows(self):
        page = self.page("setup")

        def turn_off():
            page._autostart.set(False)
            page._toggle_autostart()

        self.both(turn_off, lambda: "autostart" in self.names())

    def test_turning_on_start_with_windows_needs_no_check(self):
        page = self.page("setup")
        page._autostart.set(True)
        page._toggle_autostart()
        self.assertEqual((self.hello.prompts, self.names()), ([], ["autostart"]))

    def test_clearing_the_log(self):
        self.both(self.page("log")._clear, lambda: LOG_FILE.stat().st_size == 0)

    def test_window_cannot_be_navigated_or_closed_during_a_prompt(self):
        seen = {}
        started, release = threading.Event(), threading.Event()

        def hold():
            started.set()
            release.wait(5)

        def meddle():
            if not started.is_set():
                self.window.after(20, meddle)
                return
            seen["verifying"] = self.window.verifying
            self.window.show("log")
            self.window.close()
            seen["second"] = self.window.authorize("something else")
            seen["page"] = self.window._current
            release.set()

        self.hello.during = hold
        home = self.page("home")
        self.window.show("home")
        self.window.after(20, meddle)
        self.assertTrue(self.window.authorize("stop protection"))
        self.assertEqual((seen["verifying"], seen["second"], seen["page"] is home), (True, False, True))
        self.assertTrue(self.window.winfo_exists())
        self.assertFalse(self.window.verifying)


class TrayGates(unittest.TestCase):
    """The menu logic on a stand-in object, so no tray icon is created."""

    class Stub:
        def __init__(self, gate):
            self._gate, self._asking = gate, threading.Lock()
            self.done, self.notices = [], []
            self._window = 0

        def notify(self, text):
            self.notices.append(text)

    def run_guarded(self, answer):
        hello = Hello()
        hello.answer = answer
        stub = self.Stub(gui.Gate(lambda: (True, 0), verify=hello))
        TrayIcon._guarded(stub, "stop protection", lambda: stub.done.append(True))
        end = time.time() + 5
        while stub._asking.locked() and time.time() < end:
            time.sleep(0.02)
        return stub

    def test_cancel_and_approve(self):
        refused = self.run_guarded("CANCELED")
        self.assertEqual(refused.done, [])
        self.assertTrue(refused.notices)
        self.assertEqual(self.run_guarded("VERIFIED").done, [True])

    def test_only_one_prompt_at_a_time(self):
        stub = self.Stub(gui.Gate(lambda: (True, 0), verify=Hello()))
        stub._asking.acquire()
        TrayIcon._guarded(stub, "x", lambda: stub.done.append(True))
        self.assertEqual(stub.done, [])

    def test_which_menu_entries_are_guarded(self):
        for command, guarded in (
            (_QUIT, True), (_PAUSE_15, True), (_PAUSE_60, True), (_RESUME, False), (_OPEN_APP, False),
        ):
            used = []
            stub = mock.Mock()
            stub._guarded.side_effect = lambda action, then: used.append(action)
            with mock.patch("presence_watchdog.tray.open_gui"):
                TrayIcon._on_command(stub, 0, 0, command, 0)
            self.assertEqual(bool(used), guarded, command)
            if guarded:
                stub.close.assert_not_called()


class CommandLineGates(unittest.TestCase):
    def run_stop(self, protecting, allowed):
        asked, stops = [], []
        signal = mock.Mock()
        signal.set.side_effect = lambda: stops.append(True)
        with mock.patch.object(winsys, "is_running", lambda: True), \
                mock.patch.object(winsys, "StopSignal", lambda: signal), \
                mock.patch.object(control, "is_protecting", lambda: protecting), \
                mock.patch.object(cli, "_allowed", lambda action: asked.append(action) or allowed), \
                mock.patch.object(cli, "_say", lambda _text: None):
            code = cli._stop(None)
        return code, len(asked), len(stops)

    def test_stop_command(self):
        self.assertEqual(self.run_stop(protecting=True, allowed=False), (1, 1, 0))
        self.assertEqual(self.run_stop(protecting=True, allowed=True), (0, 1, 1))
        self.assertEqual(self.run_stop(protecting=False, allowed=False), (0, 0, 1))

    def test_enroll_command_refused(self):
        with mock.patch.object(cli, "_allowed", lambda _a: False), \
                mock.patch.object(cli, "_say", lambda _t: None), \
                mock.patch("presence_watchdog.enroll.run_enrolment") as enrol:
            self.assertEqual(cli._enroll(None), 1)
        enrol.assert_not_called()


if __name__ == "__main__":
    if Path(os.environ["PRESENCE_WATCHDOG_DATA"]) != PROFILE_FILE.parent:
        sys.exit("The data folder was not redirected.")
    unittest.main(verbosity=2)
