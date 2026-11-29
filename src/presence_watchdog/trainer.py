"""Collect face samples from both cameras. No user interface in here.

Used by the command-line enrolment (enroll.py) and by the GUI. The caller
receives an Update after every step and draws it however it likes. No picture is
written to disk.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .cameras import COLOR, INFRARED, CameraStream, lit_frames
from .config import Config
from .faces import FaceEngine, match
from .profile import KINDS, OwnerProfile

FULL_POSES = [
    "Look at your main screen, sitting as you usually work",
    "Turn your head a little to the LEFT",
    "Turn your head a little to the RIGHT",
    "Tilt your head a little DOWN, as when typing",
    "Lean back, as when reading",
]
QUICK_POSES = ["Sit the way you want to be recognised (move your head slightly)"]
QUICK_SAMPLES = 10  # per camera for the single quick pose

MIN_SAMPLES_NEW = 15  # per camera, for a profile from scratch
MIN_SAMPLES_ADDED = 5  # per camera, when adding to a profile

_GET_READY_S = 3.0
_SAMPLE_GAP_S = 0.35
_POSE_TIMEOUT_S = 25.0


class Cancelled(Exception):
    pass


@dataclass
class Update:
    image: np.ndarray  # BGR preview, never saved
    box: tuple[int, int, int, int] | None
    step: int
    steps: int
    pose: str
    countdown: float  # seconds until recording starts; 0 = recording
    taken: dict[str, int] = field(default_factory=dict)
    wanted: int = 0
    problem: str = ""


def single_face(engine: FaceEngine, image: np.ndarray, min_width: float):
    """(detection, problem). Training needs exactly one face in view."""
    faces = [d for d in engine.detect(image) if d.box[2] / image.shape[1] >= min_width]
    if not faces:
        return None, "No face found"
    if len(faces) > 1:
        return None, "More than one face: only you may be in view"
    return faces[0], ""


async def capture_samples(
    config: Config,
    engine: FaceEngine,
    poses: list[str],
    samples_per_pose: int,
    on_update: Callable[[Update], None],
    cancelled: Callable[[], bool] = lambda: False,
    on_message: Callable[[str], None] = lambda _text: None,
) -> dict[str, list]:
    """Embeddings per camera kind. Raises Cancelled."""

    def check_cancel() -> None:
        if cancelled():
            raise Cancelled

    samples: dict[str, list] = {kind: [] for kind in KINDS}
    rules = {COLOR: config.color, INFRARED: config.infrared}
    streams: dict[str, CameraStream] = {}
    try:
        for kind in KINDS:
            check_cancel()
            if not rules[kind].enabled:
                continue
            stream = CameraStream(kind, rules[kind].name_contains)
            try:
                await stream.__aenter__()
                await stream.wait_first_frame()
                streams[kind] = stream
                on_message(f"{kind} camera ready: {stream.name}")
            except Exception as error:
                await stream.close()
                on_message(f"WARNING: {kind} camera unavailable: {error}")
        if not streams:
            raise RuntimeError("No camera is available")

        preview_kind = COLOR if COLOR in streams else INFRARED
        preview = np.zeros((720, 1280, 3), dtype=np.uint8)
        for number, pose in enumerate(poses, start=1):
            ready_at = time.monotonic() + _GET_READY_S
            give_up_at = ready_at + _POSE_TIMEOUT_S
            taken = {kind: 0 for kind in streams}
            last_taken = {kind: 0.0 for kind in streams}
            box, problem = None, ""
            while any(count < samples_per_pose for count in taken.values()):
                check_cancel()
                if time.monotonic() > give_up_at:
                    break
                recording = time.monotonic() >= ready_at
                for kind, stream in streams.items():
                    # Short burst, so infrared has both a lit and a dark frame.
                    frames = await stream.collect(0.12)
                    if kind == INFRARED:
                        frames = lit_frames(frames) if len(frames) > 1 else []
                    if not frames:
                        continue
                    image = frames[-1].image
                    detection, found_problem = single_face(engine, image, rules[kind].min_face_width)
                    if kind == preview_kind:
                        preview, problem = image, found_problem
                        box = detection.box if detection else None
                    due = time.monotonic() - last_taken[kind] >= _SAMPLE_GAP_S
                    if recording and detection and due and taken[kind] < samples_per_pose:
                        samples[kind].append(engine.embed(image, detection))
                        taken[kind] += 1
                        last_taken[kind] = time.monotonic()
                on_update(
                    Update(
                        preview, box, number, len(poses), pose,
                        max(0.0, ready_at - time.monotonic()), dict(taken), samples_per_pose, problem,
                    )
                )
                await asyncio.sleep(0)
            on_message(f"step {number}: " + ", ".join(f"{k} {v}" for k, v in taken.items()))
    finally:
        for stream in streams.values():
            await stream.close()
    return samples


def drop_thin_cameras(samples: dict[str, list], minimum: int) -> list[str]:
    """Discard a camera's samples if there are too few. Returns their names."""
    thin = [kind for kind, vectors in samples.items() if 0 < len(vectors) < minimum]
    for kind in thin:
        samples[kind].clear()
    return thin


def consistency(vectors: list) -> tuple[float, float] | None:
    """How well each sample is recognised by the others: (median, lowest)."""
    if len(vectors) < 4:
        return None
    matrix = np.stack(vectors) @ np.stack(vectors).T
    np.fill_diagonal(matrix, -1.0)
    scores = np.sort(matrix, axis=1)[:, -3:].mean(axis=1)
    return float(np.median(scores)), float(scores.min())


@dataclass
class Resemblance:
    """Do new samples look like the person already in the profile?"""

    matches: bool
    medians: dict[str, float]  # only cameras that could be compared


def resemblance(samples: dict[str, list], profile: OwnerProfile, config: Config) -> Resemblance:
    """Guards against adding somebody else's face to the profile.

    At least one camera must say clearly "same person", and none may say
    clearly "someone else". With nothing to compare, the answer is no.
    """
    rules = {COLOR: config.color, INFRARED: config.infrared}
    medians = {}
    for kind, vectors in samples.items():
        templates = profile.templates(kind)
        if vectors and len(templates):
            medians[kind] = float(np.median([match(v, templates) for v in vectors]))
    clearly_same = any(m >= rules[k].owner_threshold for k, m in medians.items())
    clearly_other = any(m < rules[k].stranger_threshold for k, m in medians.items())
    return Resemblance(clearly_same and not clearly_other, medians)
