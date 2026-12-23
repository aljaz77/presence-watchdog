"""Drives the watch loop with a fake clock, fake cameras and a fake lock."""

import unittest

from presence_watchdog.checker import CheckResult
from presence_watchdog.config import Config
from presence_watchdog.policy import CameraReport, Verdict
from presence_watchdog.service import PauseControl, Service


class World:
    def __init__(self, dry_run=False):
        self.now = 1000.0
        self.verdict = Verdict.OWNER
        self.locked = False
        self.remote = False
        self.checks = 0
        self.locks = 0
        self.notices = []
        self.statuses = []
        self.errors = {}
        self.during_check = lambda: None
        self.idle_s = None
        self.screen = []
        self.forgotten = 0
        self.person_failed = False
        self.pause = PauseControl(clock=lambda: self.now)
        self.service = Service(
            Config(),
            check=self.check,
            lock=self.lock,
            session_locked=lambda: self.locked,
            remote_session=lambda: self.remote,
            wait=lambda _s: False,
            pause=self.pause,
            dry_run=dry_run,
            clock=lambda: self.now,
            on_status=self.statuses.append,
            on_notice=self.notices.append,
            idle_seconds=lambda: self.idle_s,
            keep_screen_on=lambda on: self.screen.append(on) or True,
            forget_view=self.forget,
        )

    def forget(self):
        self.forgotten += 1

    def check(self):
        self.checks += 1
        self.during_check()
        off = CameraReport.unavailable()
        return CheckResult(self.verdict, off, off, dict(self.errors), person_failed=self.person_failed)

    def lock(self):
        self.locks += 1
        self.locked = True
        return True

    def advance(self, seconds):
        """Run the loop for this much fake time."""
        end = self.now + seconds
        while self.now < end:
            self.now += self.service.step()


class PresenceOptionTests(unittest.TestCase):
    def world(self, **lock):
        world = World()
        for key, value in lock.items():
            world.service.config.lock.__dict__[key] = value
        world.advance(30)  # past the grace period, owner recognised
        return world

    def test_turned_away_is_forgiven_only_for_a_while(self):
        world = self.world(smart_presence=True, smart_hold_s=60.0)
        world.verdict = Verdict.UNCERTAIN
        world.advance(50)
        self.assertEqual(world.locks, 0)
        world.advance(40)
        self.assertEqual(world.locks, 1)

    def test_typing_covers_an_unseen_face_until_it_stops(self):
        world = self.world(smart_presence=True)
        world.verdict = Verdict.NOBODY
        world.idle_s = 2.0
        world.advance(60)
        self.assertEqual(world.locks, 0)
        world.idle_s = 60.0
        world.advance(20)
        self.assertEqual(world.locks, 1)

    def test_stranger_typing_locks_and_ends_the_hold(self):
        world = self.world(smart_presence=True)
        world.idle_s = 1.0
        world.verdict = Verdict.STRANGER
        world.advance(10)
        self.assertEqual(world.locks, 1)

    def test_empty_chair_ignored_but_stranger_still_locks(self):
        world = self.world(lock_on_empty_chair=False)
        world.verdict = Verdict.NOBODY
        world.advance(600)
        self.assertEqual(world.locks, 0)
        self.assertEqual(world.statuses[-1], "Watching, an empty chair does not lock, screen kept on")
        world.verdict = Verdict.STRANGER
        world.advance(20)
        self.assertEqual(world.locks, 1)


    def test_screen_stays_on_only_while_watching_in_that_mode(self):
        self.assertEqual(self.world().screen, [])
        world = self.world(lock_on_empty_chair=False)
        self.assertEqual(world.screen, [True])
        world.pause.pause(60)
        world.advance(5)
        self.assertEqual(world.screen, [True, False])
        world.advance(100)
        self.assertEqual(world.screen, [True, False, True])
        world.verdict = Verdict.STRANGER
        world.advance(10)
        self.assertTrue(world.locked)
        self.assertEqual(world.screen[-1], False)

    def test_blocked_camera_locks_in_every_mode(self):
        for lock in ({}, {"lock_on_empty_chair": False}, {"smart_presence": True},
                     {"lock_on_empty_chair": False, "smart_presence": True}):
            world = self.world(**lock)
            world.idle_s = 1.0  # somebody is typing
            world.verdict = Verdict.BLOCKED
            world.advance(5)
            self.assertEqual(world.locks, 1, lock)

    def test_status_admits_broken_person_detection(self):
        world = self.world(lock_on_empty_chair=False)
        world.person_failed = True
        world.advance(5)
        self.assertIn("person detection not working", world.statuses[-1])

    def test_cameras_cut_off_lock_only_when_an_empty_chair_does_not(self):
        for allowed, locks in ((True, 0), (False, 1)):
            world = self.world(lock_on_empty_chair=allowed)
            world.verdict = Verdict.UNAVAILABLE
            world.errors = {"color": "CameraError: no frames", "infrared": "OSError: gone"}
            world.advance(15)
            self.assertEqual(world.locks, locks)

    def test_background_is_forgotten_after_a_break(self):
        world = self.world()
        before = world.forgotten
        world.pause.pause(10)
        world.advance(15)
        self.assertEqual(world.forgotten, before + 1)

    def test_screen_timeout_returns_without_a_usable_profile(self):
        world = self.world(lock_on_empty_chair=False)
        world.verdict = Verdict.UNAVAILABLE
        world.errors = {"profile": "no face profile"}
        world.advance(6)
        self.assertEqual(world.screen, [True])
        world.advance(30)
        self.assertEqual(world.screen, [True, False])
        self.assertEqual(world.locks, 0)

    def test_screen_timeout_returns_when_the_loop_ends(self):
        world = self.world(lock_on_empty_chair=False)
        world.service._wait = lambda _s: True
        world.service.run()
        self.assertEqual(world.screen, [True, False])

    def test_checks_come_faster_while_away(self):
        world = self.world(lock_on_empty_chair=False)
        world.verdict = Verdict.NOBODY
        world.advance(10)
        self.assertEqual(world.service.step(), world.service.config.timing.recheck_interval_s)


class ServiceTests(unittest.TestCase):
    def test_no_checks_during_start_grace(self):
        world = World()
        world.advance(15)
        self.assertEqual(world.checks, 0)

    def test_owner_present_never_locks(self):
        world = World()
        world.advance(600)
        self.assertGreater(world.checks, 50)
        self.assertEqual(world.locks, 0)

    def test_empty_chair_locks_once_then_releases_camera(self):
        world = World()
        world.advance(30)
        world.verdict = Verdict.NOBODY
        world.advance(60)
        self.assertEqual(world.locks, 1)
        checks_at_lock = world.checks
        world.advance(600)
        self.assertEqual(world.checks, checks_at_lock)

    def test_grace_after_unlock(self):
        world = World()
        world.advance(30)
        world.locked = True
        world.advance(30)
        world.locked = False
        world.verdict = Verdict.NOBODY
        before = world.checks
        world.advance(15)
        self.assertEqual((world.checks, world.locks), (before, 0))
        world.advance(40)
        self.assertEqual(world.locks, 1)

    def test_pause_stops_checks(self):
        world = World()
        world.verdict = Verdict.NOBODY
        world.pause.pause(300)
        world.advance(290)
        self.assertEqual((world.checks, world.locks), (0, 0))

    def test_pause_pressed_during_a_check_prevents_lock(self):
        world = World()
        world.verdict = Verdict.STRANGER
        world.during_check = lambda: world.pause.pause(300)
        world.advance(60)
        self.assertEqual(world.locks, 0)

    def test_remote_session_is_not_checked(self):
        world = World()
        world.remote = True
        world.verdict = Verdict.NOBODY
        world.advance(120)
        self.assertEqual((world.checks, world.locks), (0, 0))

    def test_dry_run_never_locks(self):
        world = World(dry_run=True)
        world.verdict = Verdict.STRANGER
        world.advance(600)
        self.assertEqual(world.locks, 0)
        self.assertTrue(any("would lock" in n for n in world.notices))
        self.assertEqual(world.pause.remaining(), 0)

    def test_repeated_locking_pauses_itself(self):
        world = World()
        world.verdict = Verdict.NOBODY
        for _ in range(3):
            world.advance(40)
            world.locked = False  # the owner signs back in
        self.assertEqual(world.locks, 3)
        self.assertGreater(world.pause.remaining(), 0)

    def test_dead_camera_warns_and_does_not_lock(self):
        world = World()
        world.verdict = Verdict.UNAVAILABLE
        world.advance(300)
        self.assertEqual(world.locks, 0)
        self.assertEqual(len(world.notices), 1)
        self.assertIn("NOT being protected", world.notices[0])
        self.assertIn("NOT PROTECTING", world.statuses[-1])

    def test_one_failing_camera_is_reported(self):
        world = World()
        world.errors = {"infrared": "OSError: no such camera"}
        world.advance(300)
        self.assertEqual(world.locks, 0)
        self.assertEqual(world.statuses[-1], "Watching with one camera: infrared camera not working")
        self.assertEqual(len(world.notices), 1)
        self.assertIn("infrared camera is not working", world.notices[0])

    def test_colour_only_setting_is_shown(self):
        world = World()
        config = Config()
        config.infrared.enabled = False
        world.service.apply_config(config)
        world.advance(60)
        self.assertEqual(world.statuses[-1], "Watching with the colour camera only")
        self.assertEqual(world.notices, [])


class SettingsChangeTests(unittest.TestCase):
    def config(self, **lock):
        config = Config()
        for key, value in lock.items():
            config.set("lock", key, value)
        return config

    def test_new_settings_apply_to_a_running_loop(self):
        world = World()
        world.advance(30)
        world.verdict = Verdict.NOBODY
        pending = [self.config(checks_nobody=50)]
        world.service._new_config = lambda: pending.pop() if pending else None
        world.advance(40)
        self.assertEqual(world.locks, 0)
        self.assertEqual(world.service.config.lock.checks_nobody, 50)

    def test_dead_camera_locks_only_when_asked_to(self):
        world = World()
        world.service.apply_config(self.config(lock_when_camera_unavailable_after=4))
        world.verdict = Verdict.UNAVAILABLE
        world.advance(60)
        self.assertEqual(world.locks, 1)

    def test_lock_loop_protection_can_be_switched_off(self):
        world = World()
        world.service.apply_config(self.config(lock_loop_protection=False))
        world.verdict = Verdict.NOBODY
        for _ in range(5):
            world.advance(40)
            world.locked = False
        self.assertEqual(world.locks, 5)
        self.assertEqual(world.pause.remaining(), 0)

    def test_notifications_can_be_switched_off(self):
        world = World(dry_run=True)
        config = Config()
        config.app.show_notifications = False
        world.service.apply_config(config)
        world.verdict = Verdict.STRANGER
        world.advance(120)
        self.assertEqual(world.notices, [])


if __name__ == "__main__":
    unittest.main()
