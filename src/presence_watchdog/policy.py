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


class LockPolicy:
    """Accumulates evidence across checks.

    Each suspicious verdict adds 1/N to a score, where N is the number of checks
    of that kind needed to lock. So mixed sequences (nobody, uncertain, nobody)
    add up correctly. One clear sighting of the owner resets the score.
    A check with no usable camera changes nothing.
    """

    _EPSILON = 1e-9

    def __init__(self, rules: LockRules):
        self.rules = rules
        self.score = 0.0

    def reset(self) -> None:
        self.score = 0.0

    def _checks_needed(self, verdict: Verdict) -> int | None:
        r = self.rules
        if verdict is Verdict.NOBODY:
            return r.checks_nobody
        if verdict is Verdict.STRANGER:
            return r.checks_stranger
        if verdict is Verdict.UNCERTAIN:
            return r.checks_uncertain
        if verdict is Verdict.SPOOF:
            return r.checks_spoof
        if verdict is Verdict.OWNER_WITH_OTHERS and r.lock_when_others_present:
            return r.checks_others_present
        return None

    def update(self, verdict: Verdict) -> Decision:
        if verdict is Verdict.UNAVAILABLE:
            return Decision(False, self.score)
        needed = self._checks_needed(verdict)
        if needed is None:
            self.reset()
            return Decision(False, 0.0)
        self.score += 1.0 / needed
        if self.score >= 1.0 - self._EPSILON:
            self.reset()
            return Decision(True, 1.0, verdict.value)
        return Decision(False, self.score)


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
        f"uncertain x{r.checks_uncertain}, spoof x{r.checks_spoof}; "
        f"lock when others present: {r.lock_when_others_present}; "
        f"IR confirmation: {r.require_ir_confirmation}"
    )
