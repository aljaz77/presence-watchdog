"""Continuous view of what both cameras see and how it is judged. Never locks.

No user interface in here: the caller receives LiveFrame objects. Pictures stay
in memory.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import cv2
import numpy as np

from .cameras import INFRARED, CameraStream, lit_frames
from .config import Config
from .faces import FaceEngine
from .policy import CameraReport, Verdict, fuse, summarize
from .profile import KINDS, OwnerProfile

_GREEN, _RED, _AMBER = (60, 170, 40), (40, 40, 210), (0, 160, 235)  # BGR


@dataclass
class FaceInfo:
    similarity: float
    head_turn: float
    width: float
    label: str  # "you", "someone else" or "unclear"


@dataclass
class LiveCamera:
    image: np.ndarray | None = None  # mirrored, with boxes drawn
    faces: list[FaceInfo] = field(default_factory=list)
    problem: str = ""


@dataclass
class LiveFrame:
    cameras: dict[str, LiveCamera]
    verdict: Verdict


def annotate(image: np.ndarray, found, rules, out_width: int) -> tuple[np.ndarray, list[FaceInfo]]:
    """Mirrored, resized copy with one coloured box per face."""
    scale = out_width / image.shape[1]
    view = cv2.flip(cv2.resize(image, (out_width, int(image.shape[0] * scale))), 1)
    faces = []
    for detection, observation in found:
        if observation.similarity >= rules.owner_threshold:
            label, colour = "you", _GREEN
        elif observation.frontal and observation.similarity < rules.stranger_threshold:
            label, colour = "someone else", _RED
        else:
            label, colour = "unclear", _AMBER
        x, y, w, h = (int(v * scale) for v in detection.box)
        left = out_width - x - w
        cv2.rectangle(view, (left, y), (left + w, y + h), colour, 2)
        text = f"{label} {observation.similarity:.2f}"
        origin = (max(left, 2), max(y - 8, 16))
        cv2.putText(view, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(view, text, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.55, colour, 1, cv2.LINE_AA)
        faces.append(FaceInfo(observation.similarity, detection.head_turn, observation.width, label))
    return view, faces


async def run_live_view(
    config: Config,
    engine: FaceEngine,
    profile: OwnerProfile,
    on_frame: Callable[[LiveFrame], None],
    cancelled: Callable[[], bool],
    out_width: int = 480,
) -> None:
    rules = {kind: getattr(config, kind) for kind in KINDS}
    streams: dict[str, CameraStream] = {}
    problems: dict[str, str] = {}
    history = {kind: deque(maxlen=4) for kind in KINDS}
    try:
        for kind in KINDS:
            if not rules[kind].enabled:
                problems[kind] = "Switched off in Settings"
                continue
            stream = CameraStream(kind, rules[kind].name_contains)
            try:
                await stream.__aenter__()
                await stream.wait_first_frame()
                streams[kind] = stream
            except Exception as error:
                await stream.close()
                problems[kind] = f"Unavailable: {error}"
        while not cancelled():
            state = {kind: LiveCamera(problem=problems.get(kind, "")) for kind in KINDS}
            for kind, stream in streams.items():
                frames = await stream.collect(0.15)
                if kind == INFRARED:
                    frames = lit_frames(frames) if len(frames) > 1 else []
                if not frames:
                    continue
                image = frames[-1].image
                templates = profile.templates(kind)
                found = engine.observe_boxes(image, templates, rules[kind])
                view, faces = annotate(image, found, rules[kind], out_width)
                state[kind] = LiveCamera(view, faces, "" if len(templates) else "Not trained")
                if len(templates):
                    history[kind].append([observation for _, observation in found])
            reports = {
                kind: summarize(list(history[kind]), rules[kind]) if history[kind]
                else CameraReport.unavailable()
                for kind in KINDS
            }
            on_frame(LiveFrame(state, fuse(reports["color"], reports["infrared"], config.lock)))
            await asyncio.sleep(0.02)
    finally:
        for stream in streams.values():
            await stream.close()
