import unittest

from presence_watchdog.config import CameraRules, LockRules
from presence_watchdog.policy import (
    CameraReport,
    FaceObs,
    LockLoopBreaker,
    LockPolicy,
    Verdict,
    fuse,
    summarize,
)

# Fixed values, so these tests do not change when the defaults do (they did in 0.4.0).
RULES = CameraRules(owner_threshold=0.40, stranger_threshold=0.30, min_face_width=0.06)
COUNTS = dict(checks_nobody=3, checks_stranger=2, checks_uncertain=5, checks_spoof=3)


def me(width=0.12):
    return FaceObs(0.70, width, True)


def other(width=0.12, frontal=True):
    return FaceObs(0.05, width, frontal)


def maybe():
    return FaceObs(0.35, 0.12, True)


def report(*faces, frames=4):
    return summarize([list(faces) for _ in range(frames)], RULES)


NOTHING = report()
OFF = CameraReport.unavailable()


class SummarizeTests(unittest.TestCase):
    def test_no_frames_means_unavailable(self):
        self.assertFalse(summarize([], RULES).available)

    def test_owner(self):
        result = report(me())
        self.assertTrue(result.owner)
        self.assertFalse(result.stranger)

    def test_stranger(self):
        result = report(other())
        self.assertTrue(result.stranger)
        self.assertFalse(result.owner)

    def test_single_bad_frame_is_not_a_stranger(self):
        result = summarize([[other()], [], [], []], RULES)
        self.assertFalse(result.stranger)
        self.assertTrue(result.any_face)

    def test_one_good_frame_is_enough_for_owner(self):
        self.assertTrue(summarize([[], [me()], [], []], RULES).owner)

    def test_turned_head_is_not_called_a_stranger(self):
        result = report(other(frontal=False))
        self.assertFalse(result.stranger)
        self.assertTrue(result.any_face)

    def test_far_faces_are_ignored(self):
        self.assertFalse(report(other(width=0.03)).any_face)
        self.assertFalse(report(me(width=0.03)).owner)

    def test_owner_with_someone_beside(self):
        result = report(me(), other())
        self.assertTrue(result.owner_and_stranger)

    def test_owner_alone_is_not_together(self):
        self.assertFalse(report(me()).owner_and_stranger)


class FuseTests(unittest.TestCase):
    def verdict(self, color, infrared, **rules):
        return fuse(color, infrared, LockRules(**rules))

    def test_both_see_owner(self):
        self.assertIs(self.verdict(report(me()), report(me())), Verdict.OWNER)

    def test_dark_room_infrared_alone_confirms_owner(self):
        self.assertIs(self.verdict(NOTHING, report(me())), Verdict.OWNER)

    def test_colour_owner_with_weak_infrared_match_is_owner(self):
        self.assertIs(self.verdict(report(me()), report(maybe())), Verdict.OWNER)

    def test_photo_on_phone_is_flagged(self):
        self.assertIs(self.verdict(report(me()), NOTHING), Verdict.SPOOF)

    def test_infrared_confirmation_can_be_switched_off(self):
        self.assertIs(
            self.verdict(report(me()), NOTHING, require_ir_confirmation=False), Verdict.OWNER
        )

    def test_broken_infrared_does_not_flag_owner(self):
        self.assertIs(self.verdict(report(me()), OFF), Verdict.OWNER)

    def test_empty_chair(self):
        self.assertIs(self.verdict(NOTHING, NOTHING), Verdict.NOBODY)

    def test_stranger(self):
        self.assertIs(self.verdict(report(other()), report(other())), Verdict.STRANGER)

    def test_owner_in_either_camera_beats_stranger_in_other(self):
        self.assertIs(self.verdict(report(other()), report(me())), Verdict.OWNER)

    def test_unclear_face(self):
        self.assertIs(self.verdict(report(maybe()), NOTHING), Verdict.UNCERTAIN)

    def test_others_present(self):
        self.assertIs(self.verdict(report(me(), other()), report(me())), Verdict.OWNER_WITH_OTHERS)

    def test_no_cameras(self):
        self.assertIs(self.verdict(OFF, OFF), Verdict.UNAVAILABLE)


class LockPolicyTests(unittest.TestCase):
    def feed(self, verdicts, **rules):
        policy = LockPolicy(LockRules(**{**COUNTS, **rules}))
        return [policy.update(v).lock for v in verdicts]

    def test_nobody_locks_on_third_check(self):
        self.assertEqual(self.feed([Verdict.NOBODY] * 3), [False, False, True])

    def test_stranger_locks_on_second_check(self):
        self.assertEqual(self.feed([Verdict.STRANGER] * 2), [False, True])

    def test_uncertain_needs_five(self):
        self.assertEqual(self.feed([Verdict.UNCERTAIN] * 5), [False] * 4 + [True])

    def test_spoof_needs_three(self):
        self.assertEqual(self.feed([Verdict.SPOOF] * 3), [False, False, True])

    def test_owner_resets(self):
        sequence = [Verdict.NOBODY, Verdict.NOBODY, Verdict.OWNER, Verdict.NOBODY, Verdict.NOBODY]
        self.assertFalse(any(self.feed(sequence)))

    def test_mixed_evidence_adds_up(self):
        sequence = [Verdict.NOBODY, Verdict.STRANGER, Verdict.NOBODY]
        self.assertEqual(self.feed(sequence), [False, False, True])

    def test_camera_failure_neither_adds_nor_resets(self):
        sequence = [Verdict.NOBODY, Verdict.NOBODY, Verdict.UNAVAILABLE, Verdict.NOBODY]
        self.assertEqual(self.feed(sequence), [False, False, False, True])

    def test_camera_failure_alone_never_locks(self):
        self.assertFalse(any(self.feed([Verdict.UNAVAILABLE] * 50)))

    def test_others_present_ignored_by_default(self):
        self.assertFalse(any(self.feed([Verdict.OWNER_WITH_OTHERS] * 10)))

    def test_others_present_can_lock(self):
        self.assertEqual(
            self.feed([Verdict.OWNER_WITH_OTHERS] * 3, lock_when_others_present=True),
            [False, False, True],
        )


class LockLoopBreakerTests(unittest.TestCase):
    def test_trips_on_third_lock_inside_window(self):
        breaker = LockLoopBreaker(LockRules())
        self.assertEqual([breaker.record_lock(t) for t in (0, 60, 120)], [False, False, True])

    def test_spread_out_locks_are_fine(self):
        breaker = LockLoopBreaker(LockRules())
        self.assertFalse(any(breaker.record_lock(t) for t in (0, 400, 800, 1200)))


class PresenceOptionTests(unittest.TestCase):
    def policy(self, **kwargs):
        rules = LockRules(checks_nobody=2, checks_stranger=2, checks_uncertain=3, **kwargs)
        return LockPolicy(rules)

    def test_smart_presence_is_off_by_default(self):
        policy = self.policy()
        policy.update(Verdict.OWNER, 0.0, 0.0)
        self.assertTrue(policy.update(Verdict.UNCERTAIN, 1.0, 0.0).score > 0)

    def test_nothing_is_held_before_the_owner_was_seen(self):
        policy = self.policy(smart_presence=True)
        self.assertEqual(policy.update(Verdict.UNCERTAIN, 1.0, 0.0).held, "")

    def test_hold_needs_a_face_or_input_and_expires(self):
        policy = self.policy(smart_presence=True, smart_hold_s=60.0)
        policy.update(Verdict.OWNER, 0.0)
        self.assertTrue(policy.update(Verdict.UNCERTAIN, 10.0, None).held)
        self.assertTrue(policy.update(Verdict.NOBODY, 20.0, 1.0).held)
        self.assertFalse(policy.update(Verdict.NOBODY, 30.0, 30.0).held)
        self.assertFalse(policy.update(Verdict.UNCERTAIN, 61.0, 0.0).held)

    def test_stranger_or_photo_ends_the_hold(self):
        for verdict in (Verdict.STRANGER, Verdict.SPOOF, Verdict.BLOCKED):
            policy = self.policy(smart_presence=True)
            policy.update(Verdict.OWNER, 0.0)
            policy.update(verdict, 1.0, 0.0)
            self.assertEqual(policy.update(Verdict.UNCERTAIN, 2.0, 0.0).held, "", verdict)

    def test_reset_forgets_the_owner(self):
        policy = self.policy(smart_presence=True)
        policy.update(Verdict.OWNER, 0.0)
        policy.reset()
        self.assertEqual(policy.update(Verdict.UNCERTAIN, 1.0, 0.0).held, "")

    def test_person_without_a_face_is_held_only_for_the_owner_and_a_while(self):
        policy = self.policy(smart_presence=True, smart_hold_s=60.0)
        self.assertFalse(policy.update(Verdict.NOBODY, 0.0, None, person=True).held)
        policy.update(Verdict.OWNER, 1.0)
        for now in (10.0, 20.0, 30.0):
            self.assertTrue(policy.update(Verdict.NOBODY, now, None, person=True).held)
        policy.update(Verdict.NOBODY, 62.0, None, person=True)
        self.assertTrue(policy.update(Verdict.NOBODY, 63.0, None, person=True).lock)

    def test_person_means_nothing_without_smart_presence(self):
        policy = self.policy()
        policy.update(Verdict.OWNER, 0.0)
        policy.update(Verdict.NOBODY, 1.0, None, person=True)
        self.assertTrue(policy.update(Verdict.NOBODY, 2.0, None, person=True).lock)

    def hidden(self, policy, now):
        return policy.update(Verdict.NOBODY, now, None, person=True)

    def test_hidden_face_locks_while_away(self):
        for smart in (False, True):
            policy = self.policy(lock_on_empty_chair=False, smart_presence=smart)
            policy.update(Verdict.OWNER, 0.0)
            policy.update(Verdict.NOBODY, 1.0)
            policy.update(Verdict.NOBODY, 2.0)
            self.assertFalse(self.hidden(policy, 3.0).lock)
            decision = self.hidden(policy, 4.0)
            self.assertTrue(decision.lock)
            self.assertIn("person", decision.reason)

    def test_owner_turned_away_is_tolerated_and_a_quick_swap_only_that_long(self):
        for smart in (False, True):
            policy = self.policy(lock_on_empty_chair=False, smart_presence=smart, smart_hold_s=60.0)
            policy.update(Verdict.OWNER, 0.0)
            for now in range(5, 60, 5):
                self.assertFalse(self.hidden(policy, now).lock)
            self.assertFalse(self.hidden(policy, 61.0).lock)
            self.assertTrue(self.hidden(policy, 65.0).lock)

    def test_people_walking_past_now_and_then_do_not_add_up(self):
        policy = self.policy(lock_on_empty_chair=False)
        for _ in range(5):
            self.assertFalse(self.hidden(policy, 0.0).lock)
            for _ in range(3):
                policy.update(Verdict.NOBODY)

    def test_ducking_once_does_not_clear_a_hidden_face(self):
        policy = self.policy(lock_on_empty_chair=False)
        self.hidden(policy, 0.0)
        policy.update(Verdict.NOBODY)
        self.assertTrue(self.hidden(policy, 2.0).lock)

    def test_unknown_face_locks_at_once_while_away(self):
        for verdict in (Verdict.STRANGER, Verdict.SPOOF, Verdict.UNCERTAIN):
            policy = self.policy(lock_on_empty_chair=False, smart_presence=True)
            policy.update(Verdict.OWNER, 0.0)
            policy.update(Verdict.NOBODY, 1.0)
            self.assertTrue(policy.update(Verdict.NOBODY, 2.0).away)
            self.assertTrue(policy.update(verdict, 3.0, 0.0).lock, verdict)

    def test_one_empty_check_is_not_away(self):
        policy = self.policy(lock_on_empty_chair=False)
        policy.update(Verdict.OWNER)
        for _ in range(2):
            policy.update(Verdict.NOBODY)
            self.assertFalse(policy.update(Verdict.UNCERTAIN).lock)

    def test_owner_coming_back_ends_away(self):
        policy = self.policy(lock_on_empty_chair=False)
        for verdict in (Verdict.NOBODY, Verdict.NOBODY, Verdict.OWNER):
            policy.update(verdict)
        self.assertFalse(policy.update(Verdict.UNCERTAIN).lock)

    def test_away_unclear_limit_can_be_relaxed(self):
        policy = self.policy(lock_on_empty_chair=False, checks_unclear_when_away=2)
        policy.update(Verdict.NOBODY)
        policy.update(Verdict.NOBODY)
        self.assertFalse(policy.update(Verdict.UNCERTAIN).lock)
        self.assertTrue(policy.update(Verdict.UNCERTAIN).lock)

    def test_ignored_empty_chair_keeps_earlier_evidence(self):
        policy = self.policy(lock_on_empty_chair=False)
        policy.update(Verdict.UNCERTAIN)
        policy.update(Verdict.UNCERTAIN)
        self.assertFalse(policy.update(Verdict.NOBODY).lock)
        self.assertTrue(policy.update(Verdict.UNCERTAIN).lock)


if __name__ == "__main__":
    unittest.main()
