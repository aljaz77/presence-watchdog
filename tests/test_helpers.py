import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from presence_watchdog import cameras
from presence_watchdog.cameras import Frame, lit_frames, spread
from presence_watchdog.config import load_config
from presence_watchdog.faces import match
from presence_watchdog.paths import CONFIG_FILE
from presence_watchdog.profile import load_profile, new_profile, save_profile
from presence_watchdog.winsys import is_session_locked


def frame(level):
    return Frame(np.full((4, 4, 3), level, dtype=np.uint8), level)


def unit(seed):
    vector = np.random.default_rng(seed).normal(size=128).astype(np.float32)
    return vector / np.linalg.norm(vector)


class CameraHelperTests(unittest.TestCase):
    def test_alternating_infrared_keeps_lit_frames(self):
        frames = [frame(v) for v in (9, 225, 9, 224, 9)]
        self.assertEqual([f.stamp for f in lit_frames(frames)], [225, 224])

    def test_steady_camera_keeps_everything(self):
        frames = [frame(v) for v in (100, 105, 110)]
        self.assertEqual(len(lit_frames(frames)), 3)

    def test_spread(self):
        self.assertEqual(spread(list(range(10)), 4), [0, 3, 6, 9])
        self.assertEqual(spread([1, 2], 4), [1, 2])
        self.assertEqual(spread([1, 2, 3], 1), [3])


class CameraOpenTests(unittest.TestCase):
    def stream(self, failures):
        stream = cameras.CameraStream(cameras.COLOR)
        calls = []

        async def fake_open():
            calls.append(1)
            if len(calls) <= failures:
                raise OSError("The system cannot find the path specified")

        stream._open = fake_open
        return stream, calls

    def open(self, stream):
        async def run():
            async with stream:
                pass

        with mock.patch.object(cameras, "_RETRY_PAUSE_S", 0):
            asyncio.run(run())

    def test_one_failed_open_is_retried(self):
        stream, calls = self.stream(failures=1)
        self.open(stream)
        self.assertEqual(len(calls), 2)

    def test_a_camera_that_stays_broken_still_fails(self):
        stream, calls = self.stream(failures=5)
        with self.assertRaises(OSError):
            self.open(stream)
        self.assertEqual(len(calls), 2)


class ConfigTests(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            path.write_text(text, encoding="utf-8")
            return load_config(path)

    def test_shipped_config_is_valid(self):
        load_config(CONFIG_FILE)

    def test_typo_is_an_error(self):
        with self.assertRaises(ValueError):
            self.load("[lock]\nchecks_nobdy = 3\n")

    def test_wrong_type_is_an_error(self):
        with self.assertRaises(ValueError):
            self.load('[lock]\nlock_when_others_present = "no"\n')

    def test_nonsense_thresholds_are_an_error(self):
        with self.assertRaises(ValueError):
            self.load("[color]\nstranger_threshold = 0.9\n")


class ProfileTests(unittest.TestCase):
    def test_round_trip_is_encrypted(self):
        original = new_profile([unit(1), unit(2)], [unit(3)])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "owner.bin"
            save_profile(original, path)
            self.assertNotIn(b"infrared", path.read_bytes())
            loaded = load_profile(path)
        np.testing.assert_array_equal(loaded.color, original.color)
        np.testing.assert_array_equal(loaded.infrared, original.infrared)

    def test_match_uses_three_best(self):
        a = unit(1)
        templates = np.stack([a, a, a, unit(2)])
        self.assertAlmostEqual(match(a, templates), 1.0, places=5)

    def test_empty_templates_never_match(self):
        self.assertEqual(match(unit(1), np.empty((0, 128), dtype=np.float32)), -1.0)


class WindowsTests(unittest.TestCase):
    def test_lock_state_is_readable(self):
        # Tests run on an unlocked desktop.
        self.assertIs(is_session_locked(), False)


if __name__ == "__main__":
    unittest.main()
