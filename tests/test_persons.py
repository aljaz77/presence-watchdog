"""Person detection: the rules around it with a fake, and the real model on
pictures without people. That it finds people is checked by tools/persontest.py."""

import asyncio
import unittest
from unittest import mock

import numpy as np

from presence_watchdog import checker
from presence_watchdog.cameras import Frame
from presence_watchdog.config import Config
from presence_watchdog.paths import PERSON_MODEL
from presence_watchdog.persons import PersonDetector, PersonFinder, PersonObs
from presence_watchdog.policy import Verdict
from presence_watchdog.profile import new_profile


class FakeDetector:
    def __init__(self, scores):
        self.scores = iter(scores)

    def best(self, _image):
        score = next(self.scores)
        return None if score is None else PersonObs(score, 0.4)


class PersonFinderTests(unittest.TestCase):
    def present(self, *scores):
        return PersonFinder(lambda: FakeDetector(scores)).present([None] * len(scores))

    def test_needs_two_pictures(self):
        self.assertTrue(self.present(0.1, 0.8, None, 0.8))
        self.assertFalse(self.present(0.1, 0.8, None, 0.2))
        self.assertTrue(self.present(0.8))
        self.assertFalse(self.present())

    def test_broken_model_finds_nobody_and_is_reported_once(self):
        def broken():
            raise FileNotFoundError("no model")

        finder = PersonFinder(broken)
        with self.assertLogs("presence_watchdog", "ERROR") as logs:
            self.assertFalse(finder.present([None]))
            self.assertFalse(finder.present([None]))
        self.assertTrue(finder.failed)
        self.assertEqual(len(logs.output), 1)

    @unittest.skipUnless(PERSON_MODEL.exists(), "model not downloaded")
    def test_real_model_sees_nobody_in_empty_pictures(self):
        noise = np.random.default_rng(0).integers(0, 255, (360, 640, 3), dtype=np.uint8)
        for image in (np.full((720, 1280, 3), 128, np.uint8), noise):
            person = PersonDetector().best(image)
            self.assertTrue(person is None or person.score < 0.3)


class CheckTests(unittest.TestCase):
    def check(self, faces, smart, empty_locks=True):
        config = Config()
        config.lock.lock_on_empty_chair = empty_locks
        config.lock.smart_presence = smart
        vector = np.eye(1, 128, dtype=np.float32)
        engine = mock.Mock()
        engine.observe_boxes.return_value = [(mock.Mock(box=(270, 90, 100, 120)), f) for f in faces]
        persons = mock.Mock()
        persons.present.return_value = True
        persons.failed = False

        async def burst(*_args):
            return [Frame(np.zeros((360, 640, 3), np.uint8), i) for i in range(4)]

        with mock.patch.object(checker, "grab_burst", burst):
            result = asyncio.run(checker.run_check(config, engine, new_profile([vector[0]], [vector[0]]), persons))
        return result, persons.present.called

    def test_looks_for_a_person_only_when_needed(self):
        result, asked = self.check([], smart=True)
        self.assertEqual((result.verdict, result.person, asked), (Verdict.NOBODY, True, True))
        self.assertIn("a person", result.summary())
        result, asked = self.check([], smart=False)
        self.assertEqual((result.person, asked), (False, False))
        result, asked = self.check([], smart=False, empty_locks=False)
        self.assertEqual((result.person, asked), (True, True))
        result, asked = self.check([checker_face()], smart=True)
        self.assertEqual((result.verdict, asked), (Verdict.OWNER, False))


def checker_face():
    from presence_watchdog.policy import FaceObs

    return FaceObs(0.9, 0.3, True)


if __name__ == "__main__":
    unittest.main()
