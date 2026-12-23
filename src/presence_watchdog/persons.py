"""Is there a person in the picture, face or not? NanoDet, from OpenCV Zoo.

This says that somebody is there, never who. It tells "turned away" from "empty
chair", and notices a hidden face while the owner is away, see policy.LockPolicy.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import cv2
import numpy as np

from .paths import PERSON_MODEL

log = logging.getLogger("presence_watchdog")

MIN_SCORE = 0.5
MIN_WIDTH = 0.2  # share of the picture width; skips people further away

_SIZE = 416
_STRIDES = (8, 16, 32)  # what this model file has; NanoDet-Plus would add 64
_BINS = np.arange(8, dtype=np.float32)
_MEAN = (103.53, 116.28, 123.675)  # blue, green, red
_STD = np.array([57.375, 57.12, 58.395], dtype=np.float32).reshape(1, 3, 1, 1)
_PERSON = 0  # class number in COCO


@dataclass(frozen=True)
class PersonObs:
    score: float  # 0..1
    width: float  # fraction of the picture width


class PersonDetector:
    def __init__(self):
        if not PERSON_MODEL.exists():
            raise FileNotFoundError(f"Model missing: {PERSON_MODEL} (see models/MODELS.md)")
        self._net = cv2.dnn.readNet(str(PERSON_MODEL))
        self._outputs = self._net.getUnconnectedOutLayersNames()

    def best(self, image: np.ndarray, min_width: float = MIN_WIDTH) -> PersonObs | None:
        """The most certain person of at least that width, however uncertain."""
        height, width = image.shape[:2]
        scale = _SIZE / max(height, width)
        size = (round(width * scale), round(height * scale))
        square = np.zeros((_SIZE, _SIZE, 3), dtype=np.uint8)
        left, top = (_SIZE - size[0]) // 2, (_SIZE - size[1]) // 2
        square[top:top + size[1], left:left + size[0]] = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        self._net.setInput(cv2.dnn.blobFromImage(square, 1.0, mean=_MEAN) / _STD)
        outputs = self._net.forward(self._outputs)

        found = None
        # For each stride: scores per class, then the box sides as distributions.
        # OpenCV versions order the outputs differently, so go by their shape.
        by_shape = {output.shape[-2:]: output for output in outputs}
        for stride in _STRIDES:
            cells = _SIZE // stride
            scores = by_shape[cells * cells, 80]
            sides = by_shape[cells * cells, 4 * len(_BINS)]
            score = scores.reshape(cells * cells, -1)[:, _PERSON]
            sides = sides.reshape(cells * cells, 4, len(_BINS))
            weights = np.exp(sides - sides.max(axis=2, keepdims=True))
            distance = (weights @ _BINS) / weights.sum(axis=2) * stride
            center = np.tile(np.arange(cells) * stride + (stride - 1) / 2, cells)
            x1 = np.clip(center - distance[:, 0], left, left + size[0])
            x2 = np.clip(center + distance[:, 2], left, left + size[0])
            box_width = (x2 - x1) / size[0]
            score = np.where(box_width >= min_width, score, 0.0)
            top_cell = int(score.argmax())
            if score[top_cell] > 0 and (found is None or score[top_cell] > found.score):
                found = PersonObs(float(score[top_cell]), float(box_width[top_cell]))
        return found


class PersonFinder:
    """Loads the model when first needed. Without a working model it finds
    nobody, says so once in the log, and `failed` lets the status say it."""

    def __init__(self, create=PersonDetector):
        self._create = create
        self._detector = None
        self.failed = False

    def present(self, images: list[np.ndarray]) -> bool:
        """A person in at least two pictures (or in the only one)."""
        if self.failed or not images:
            return False
        try:
            if self._detector is None:
                self._detector = self._create()
            needed = min(2, len(images))
            for image in images:
                person = self._detector.best(image)
                needed -= person is not None and person.score >= MIN_SCORE
                if needed == 0:
                    return True
        except Exception as error:
            self.failed = True
            log.error("Person detection does not work; "
                      "a person without a visible face counts as nobody there: %s", error)
        return False
