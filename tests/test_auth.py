"""The Windows Hello gate, with a fake Hello. No prompt is ever shown."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from presence_watchdog.auth import Gate, file_settings
from presence_watchdog.config import Config, save_config


class FakeHello:
    def __init__(self, answer="VERIFIED"):
        self.answer = answer
        self.prompts = []

    def __call__(self, message):
        self.prompts.append(message)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class GateTests(unittest.TestCase):
    def gate(self, answer="VERIFIED", required=True, remember=60.0):
        self.now = 100.0
        self.hello = FakeHello(answer)
        return Gate(lambda: (required, remember), verify=self.hello, clock=lambda: self.now)

    def test_switched_off_never_asks(self):
        self.assertTrue(self.gate(required=False).check("stop").allowed)
        self.assertEqual(self.hello.prompts, [])

    def test_verified_is_allowed_and_the_prompt_names_the_action(self):
        answer = self.gate().check("stop protection")
        self.assertEqual((answer.allowed, answer.unverified), (True, False))
        self.assertIn("stop protection", self.hello.prompts[0])

    def test_refusals(self):
        for result in ("CANCELED", "RETRIES_EXHAUSTED", "DEVICE_BUSY", "SOMETHING_NEW"):
            answer = self.gate(result).check("stop")
            self.assertFalse(answer.allowed, result)
            self.assertTrue(answer.message, result)

    def test_a_crashing_check_refuses_and_says_how_to_recover(self):
        answer = self.gate(OSError("boom")).check("stop")
        self.assertFalse(answer.allowed)
        self.assertIn("require_windows_hello", answer.message)

    def test_unavailable_hello_does_not_trap_the_owner_but_says_so(self):
        for result in ("DEVICE_NOT_PRESENT", "NOT_CONFIGURED_FOR_USER", "DISABLED_BY_POLICY"):
            answer = self.gate(result).check("stop")
            self.assertEqual((answer.allowed, answer.unverified), (True, True), result)
            self.assertIn("without checking", answer.message)

    def test_success_is_remembered_only_for_the_set_time(self):
        gate = self.gate(remember=60)
        gate.check("a")
        self.now += 59
        gate.check("b")
        self.assertEqual(len(self.hello.prompts), 1)
        self.now += 2
        gate.check("c")
        self.assertEqual(len(self.hello.prompts), 2)

    def test_zero_remember_asks_every_time(self):
        gate = self.gate(remember=0)
        gate.check("a")
        gate.check("b")
        self.assertEqual(len(self.hello.prompts), 2)

    def test_fresh_ignores_the_memory(self):
        gate = self.gate()
        gate.check("a")
        self.hello.answer = "CANCELED"
        self.assertFalse(gate.check("b", fresh=True).allowed)

    def test_refusal_and_unavailable_are_not_remembered(self):
        for result in ("CANCELED", "DEVICE_NOT_PRESENT"):
            gate = self.gate(result)
            gate.check("a")
            self.assertTrue(gate.needed(), result)


class FileSettingsTests(unittest.TestCase):
    def test_on_by_default_and_follows_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            read = file_settings(path)
            self.assertEqual(read(), (True, 60.0))
            config = Config()
            config.app.require_windows_hello = False
            save_config(config, path)
            self.assertEqual(read()[0], False)

    def test_unreadable_file_means_ask_every_time(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            path.write_text("[app]\nrequire_windows_hello = no\n", encoding="utf-8")
            self.assertEqual(file_settings(path)(), (True, 0.0))


class GuardedActionsTests(unittest.TestCase):
    """Every protected button, in the app, the tray and the command line.

    Runs in a separate process with its own data folder, settings file and
    Windows object names, so it cannot reach the real ones.
    """

    def test_cancelling_changes_nothing_and_approving_does(self):
        here = Path(__file__).parent
        with tempfile.TemporaryDirectory() as folder:
            environment = dict(
                os.environ,
                PRESENCE_WATCHDOG_DATA=str(Path(folder) / "data"),
                PRESENCE_WATCHDOG_CONFIG=str(Path(folder) / "config.toml"),
                PRESENCE_WATCHDOG_INSTANCE=f".gatetest{os.getpid()}",
            )
            result = subprocess.run(
                [sys.executable, str(here / "gate_scenarios.py")],
                env=environment, capture_output=True, text=True, timeout=120,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
