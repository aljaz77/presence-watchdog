"""Decision logic. Pure Python: no camera, no Windows, no OpenCV.

Flow:  FaceObs (one face in one frame)
    -> CameraReport (all frames from one camera in one check)
    -> Verdict (both cameras combined)
    -> LockPolicy (several verdicts over time -> lock or not)

Everything here is covered by tests/test_policy.py. Change behaviour here, and
change the tests with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .config import CameraRules, Config, LockRules


class Verdict(str, Enum):
    OWNER = "owner"
    OWNER_WITH_OTHERS = "owner_with_others"
    NOBODY = "nobody"
    STRANGER = "stranger"
    UNCERTAIN = "uncertain"  # a face, but neither clearly owner nor clearly not
    SPOOF = "spoof_suspected"  # owner in colour, no face at all in infrared
    BLOCKED = "camera_blocked"  # no face, and no camera sees the usual room
    UNAVAILABLE = "unavailable"  # no camera delivered pictures


@dataclass(frozen=True)
class FaceObs:
    similarity: float  # best match against the owner profile, -1..1
    width: float  # fraction of the frame width
    frontal: bool  # looking roughly towards the camera


@dataclass
class CameraReport:
    available: bool
    frames: int = 0
    any_face: bool = False  # a face of relevant size in at least one frame
    owner: bool = False
    stranger: bool = False  # clear stranger in enough frames
    owner_and_stranger: bool = False
    best_similarity: float | None = None

    @classmethod
    def unavailable(cls) -> "CameraReport":
        return cls(available=False)


def summarize(frames: list[list[FaceObs]], rules: CameraRules) -> CameraReport:
    """Reduce the faces seen in several frames of one camera to one report."""
    if not frames:
        return CameraReport.unavailable()
    # One bad frame must not brand somebody a stranger.
    needed = min(2, len(frames))
    owner = False
    any_face = False
    stranger_frames = 0
    together_frames = 0
    best: float | None = None
    for faces in frames:
        relevant = [f for f in faces if f.width >= rules.min_face_width]
        if not relevant:
            continue
        any_face = True
        top = max(f.similarity for f in relevant)
        best = top if best is None else max(best, top)
        owner_here = top >= rules.owner_threshold
        others = list(relevant)
        if owner_here:
            # Exactly one face can be the owner; judge the rest separately.
            others.remove(max(relevant, key=lambda f: f.similarity))
        stranger_here = any(
            f.frontal and f.similarity < rules.stranger_threshold for f in others
        )
        owner = owner or owner_here
        stranger_frames += stranger_here
        together_frames += owner_here and stranger_here
    return CameraReport(
        available=True,
        frames=len(frames),
        any_face=any_face,
        owner=owner,
        stranger=stranger_frames >= needed,
        owner_and_stranger=together_frames >= needed,
        best_similarity=best,
    )


def fuse(color: CameraReport, infrared: CameraReport, rules: LockRules) -> Verdict:
    """Combine both cameras into one verdict for this check."""
    if not color.available and not infrared.available:
        return Verdict.UNAVAILABLE

    if color.owner or infrared.owner:
        # A phone or monitor showing the owner's picture is visible in colour
        # but normally shows no face in infrared.
        if (
            rules.require_ir_confirmation
            and infrared.available
            and not infrared.any_face
        ):
            return Verdict.SPOOF
        if color.owner_and_stranger or infrared.owner_and_stranger:
            return Verdict.OWNER_WITH_OTHERS
        return Verdict.OWNER

    if color.stranger or infrared.stranger:
        return Verdict.STRANGER
    if color.any_face or infrared.any_face:
        return Verdict.UNCERTAIN
    return Verdict.NOBODY


@dataclass(frozen=True)
class Decision:
    lock: bool
    score: float  # 0 = all well, 1 = lock
    reason: str = ""
    held: str = ""  # why a suspicious check was forgiven
    counted: bool = False  # this check added to the score
    away: bool = False  # the chair counts as empty, and that is allowed


# Keyboard or mouse use this recent means somebody is at the laptop right now.
INPUT_RECENT_S = 10.0
# After this many quiet checks of an allowed empty chair, old evidence is dropped:
# two people walking past an hour apart are not one intruder.
CALM_CHECKS = 3


class LockPolicy:
    """Accumulates evidence across checks.

    Each suspicious verdict adds 1/N to a score, where N is the number of checks
    of that kind needed to lock. So mixed sequences (nobody, uncertain, nobody)
    add up correctly. One clear sighting of the owner resets the score.
    A check with no usable camera changes nothing.

    With `smart_presence`, for `smart_hold_s` after the owner was last
    recognised, an unclear face or a person without a visible face is forgiven,
    and so is an empty picture while the keyboard or mouse is in use. A clear stranger, a
    possible photo or a blocked camera ends this until the owner is recognised again.

    Without `lock_on_empty_chair`, as many empty checks as would have locked mean
    "away" instead. From then until the owner is recognised, forgiveness is over
    and a stranger or possible photo locks at the first check, an unclear face
    after `checks_unclear_when_away`. A person without a visible face counts too,
    unless the owner was recognised within `smart_hold_s` and the chair was not
    empty since: then it is most likely still the owner.
    """

    _EPSILON = 1e-9

    def __init__(self, rules: LockRules):
        self.rules = rules
        self.score = 0.0
        self._owner_seen: float | None = None
        self._empty_checks = 0
        self._calm_checks = 0

    @property
    def _away(self) -> bool:
        return not self.rules.lock_on_empty_chair and self._empty_checks >= self.rules.checks_nobody

    def reset(self) -> None:
        self.score = 0.0
        self._owner_seen = None
        self._empty_checks = 0
        self._calm_checks = 0

    def _owner_recent(self, now: float) -> bool:
        return self._owner_seen is not None and now - self._owner_seen <= self.rules.smart_hold_s

    def _held(self, verdict: Verdict, now: float, idle_s: float | None, person: bool) -> str:
        if not self.rules.smart_presence or not self._owner_recent(now):
            return ""
        if verdict not in (Verdict.NOBODY, Verdict.UNCERTAIN):
            return ""
        if idle_s is not None and idle_s <= INPUT_RECENT_S:
            return "keyboard or mouse in use"
        if verdict is Verdict.UNCERTAIN:
            return "a face is still there"
        if person:
            return "a person is still there"
        return ""

    def _checks_needed(self, verdict: Verdict) -> int | None:
        r = self.rules
        if self._away:
            if verdict in (Verdict.STRANGER, Verdict.SPOOF):
                return 1
            if verdict is Verdict.UNCERTAIN:
                return min(r.checks_unclear_when_away, r.checks_uncertain)
        if verdict is Verdict.NOBODY:
            return r.checks_nobody
        if verdict is Verdict.STRANGER:
            return r.checks_stranger
        if verdict is Verdict.UNCERTAIN:
            return r.checks_uncertain
        if verdict is Verdict.SPOOF:
            return r.checks_spoof
        if verdict is Verdict.BLOCKED:
            return r.checks_blocked
        if verdict is Verdict.OWNER_WITH_OTHERS and r.lock_when_others_present:
            return r.checks_others_present
        return None

    def update(
        self, verdict: Verdict, now: float = 0.0, idle_s: float | None = None, person: bool = False
    ) -> Decision:
        """`now` is a monotonic time in seconds, `idle_s` the seconds since the
        last keyboard or mouse input (None if unknown), `person` that somebody is
        there although no face is visible."""
        if verdict is Verdict.UNAVAILABLE:
            return Decision(False, self.score)
        if verdict in (Verdict.OWNER, Verdict.OWNER_WITH_OTHERS):
            self._owner_seen = now
            self._empty_checks = 0
        elif verdict in (Verdict.STRANGER, Verdict.SPOOF, Verdict.BLOCKED):
            self._owner_seen = None
        held = self._held(verdict, now, idle_s, person)
        if held:
            self.score = 0.0
            self._empty_checks = 0
            return Decision(False, 0.0, held=held)
        hidden = person and verdict is Verdict.NOBODY and not self.rules.lock_on_empty_chair
        if hidden and self._owner_recent(now):
            return Decision(False, self.score)
        if verdict is Verdict.NOBODY and not self.rules.lock_on_empty_chair and not hidden:
            # Neither for nor against: what was seen just before still counts.
            self._empty_checks += 1
            self._calm_checks += 1
            if self._calm_checks >= CALM_CHECKS:
                self.score = 0.0
            if self._away:
                self._owner_seen = None
            return Decision(False, self.score, away=self._away)
        self._calm_checks = 0
        if not self._away:
            self._empty_checks = 0  # only empty checks in a row mean "away"
        needed = self.rules.checks_person_when_away if hidden else self._checks_needed(verdict)
        if needed is None:
            self.score = 0.0
            return Decision(False, 0.0)
        self.score += 1.0 / needed
        if self.score >= 1.0 - self._EPSILON:
            self.reset()
            return Decision(True, 1.0, "person without a visible face" if hidden else verdict.value)
        return Decision(False, self.score, counted=True, away=self._away)


class LockLoopBreaker:
    """Detects repeated locking, which means recognition is failing the owner."""

    def __init__(self, rules: LockRules):
        self.rules = rules
        self._times: list[float] = []

    def record_lock(self, now: float) -> bool:
        """Remember a lock. True means: pause, something is wrong."""
        if not self.rules.lock_loop_protection:
            return False
        window_start = now - self.rules.lock_window_s
        self._times = [t for t in self._times if t >= window_start] + [now]
        if len(self._times) >= self.rules.max_locks_in_window:
            self._times.clear()
            return True
        return False


def describe(config: Config) -> str:
    t, r = config.timing, config.lock
    return (
        f"check every {t.check_interval_s:g}s, recheck {t.recheck_interval_s:g}s, "
        f"lock after nobody x{r.checks_nobody}, stranger x{r.checks_stranger}, "
        f"uncertain x{r.checks_uncertain}, spoof x{r.checks_spoof}, blocked x{r.checks_blocked}; "
        f"lock when others present: {r.lock_when_others_present}; "
        f"lock on empty chair: {r.lock_on_empty_chair}; "
        f"smart presence: {f'{r.smart_hold_s:g}s' if r.smart_presence else 'off'}; "
        f"IR confirmation: {r.require_ir_confirmation}"
    )
