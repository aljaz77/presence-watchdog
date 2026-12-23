"""Covered and moved cameras, with made-up rooms instead of a real camera."""

import asyncio
import unittest
from unittest import mock

import cv2
import numpy as np

from presence_watchdog import checker
from presence_watchdog.cameras import Frame
from presence_watchdog.config import Config
from presence_watchdog.policy import FaceObs, Verdict
from presence_watchdog.profile import new_profile
from presence_watchdog.view import CameraView, RoomView, blocked

NOISE = np.random.default_rng(5)


def room(seed):
    """A picture with structure everywhere, like furniture and shelves."""
    coarse = np.random.default_rng(seed).integers(40, 200, (36, 64), dtype=np.uint8)
    return cv2.cvtColor(cv2.resize(coarse, (640, 360), interpolation=cv2.INTER_CUBIC), cv2.COLOR_GRAY2BGR)


def shots(image, sigma=4.0):
    return [np.clip(image + NOISE.normal(0, sigma, image.shape), 0, 255).astype(np.uint8) for _ in range(4)]


HOME, ELSEWHERE = room(1), room(2)
BLACK = np.zeros_like(HOME)
FINGER = np.full_like(HOME, 0) + np.linspace(60, 200, 640).astype(np.uint8)[None, :, None]


class CameraViewTests(unittest.TestCase):
    def view(self):
        view = CameraView()
        self.assertFalse(view.look(shots(HOME)).bad)
        return view

    def test_same_room_is_fine_also_dimmer_and_nudged(self):
        for image in (HOME, HOME // 3, np.roll(HOME, 6, axis=1)):
            self.assertFalse(self.view().look(shots(image)).bad)

    def test_light_switched_off_is_not_a_cover_while_the_room_is_faintly_there(self):
        self.assertFalse(self.view().look(shots(HOME // 12, 1.0)).bad)

    def test_covered_lens_is_blind_even_without_a_known_background(self):
        for image in (BLACK, FINGER):
            self.assertTrue(self.view().look(shots(image)).blind)
            self.assertTrue(CameraView().look(shots(image)).blind)

    def test_picture_held_in_front_or_tilted_lid_is_changed_and_stays_so(self):
        view = self.view()
        for _ in range(5):
            self.assertTrue(view.look(shots(ELSEWHERE)).changed)
        self.assertFalse(view.look(shots(HOME)).bad)

    def test_person_in_the_middle_is_not_a_change(self):
        image = HOME.copy()
        image[:, 160:480] = 70
        self.assertFalse(self.view().look(shots(image)).bad)

    def test_owner_leaving_is_not_a_change(self):
        with_owner = HOME.copy()
        with_owner[:, 160:480] = ELSEWHERE[:, 160:480]
        view = CameraView()
        view.look(shots(with_owner), [(0.25, 0.75)])
        report = view.look(shots(HOME))
        self.assertFalse(report.bad)
        self.assertGreater(report.unchanged, 0.8)

    def test_moved_laptop_is_accepted_once_somebody_is_seen(self):
        view = self.view()
        view.look(shots(ELSEWHERE), [(0.4, 0.6)])
        self.assertFalse(view.look(shots(ELSEWHERE)).bad)


class RoomViewTests(unittest.TestCase):
    def test_one_free_camera_is_enough_and_reset_forgets(self):
        view = RoomView()
        self.assertFalse(blocked(view.look({"color": (shots(HOME), []), "infrared": (shots(HOME), [])})))
        self.assertFalse(blocked(view.look({"color": (shots(BLACK), []), "infrared": (shots(HOME), [])})))
        self.assertTrue(blocked(view.look({"color": (shots(BLACK), []), "infrared": (shots(ELSEWHERE), [])})))
        self.assertTrue(blocked(view.look({"color": ([], []), "infrared": (shots(BLACK), [])})))
        self.assertFalse(blocked({}))
        view.reset()
        self.assertFalse(blocked(view.look({"color": (shots(ELSEWHERE), [])})))

    def test_whole_check(self):
        vector = np.eye(1, 128, dtype=np.float32)[0]
        profile, view, engine = new_profile([vector], [vector]), RoomView(), mock.Mock()

        def check(image, face=None):
            engine.observe_boxes.return_value = [] if face is None else [(mock.Mock(box=(270, 90, 100, 120)), face)]

            async def burst(*_args):
                return [Frame(i, n) for n, i in enumerate(shots(image))]

            with mock.patch.object(checker, "grab_burst", burst):
                return asyncio.run(checker.run_check(Config(), engine, profile, None, view))

        self.assertEqual(check(HOME, FaceObs(0.9, 0.16, True)).verdict, Verdict.OWNER)
        self.assertEqual(check(HOME).verdict, Verdict.NOBODY)
        self.assertEqual(check(BLACK).verdict, Verdict.BLOCKED)
        result = check(ELSEWHERE)
        self.assertEqual(result.verdict, Verdict.BLOCKED)
        self.assertIn("view changed", result.summary())
        self.assertEqual(check(BLACK, FaceObs(0.1, 0.16, True)).verdict, Verdict.STRANGER)


if __name__ == "__main__":
    unittest.main()
