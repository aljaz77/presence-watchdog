"""Face detection (YuNet) and face recognition (SFace), both from OpenCV Zoo."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .config import CameraRules
from .paths import DETECTOR_MODEL, RECOGNIZER_MODEL
from .policy import FaceObs

DEFAULT_DETECTION_SCORE = 0.7


@dataclass
class Detection:
    row: np.ndarray  # YuNet output: box(4), 5 landmarks(10), score(1)

    @property
    def box(self) -> tuple[int, int, int, int]:
        x, y, w, h = self.row[:4]
        return int(x), int(y), int(w), int(h)

    @property
    def head_turn(self) -> float:
        """How far the nose sits from the midpoint between the eyes, as a
        fraction of the eye distance. 0 is straight ahead."""
        right_eye_x, left_eye_x = self.row[4], self.row[6]
        eye_distance = abs(left_eye_x - right_eye_x)
        if eye_distance < 1:
            return float("inf")
        return float(abs(self.row[8] - (left_eye_x + right_eye_x) / 2) / eye_distance)


class FaceEngine:
    def __init__(self):
        for model in (DETECTOR_MODEL, RECOGNIZER_MODEL):
            if not model.exists():
                raise FileNotFoundError(f"Model missing: {model} (see models/MODELS.md)")
        # Errors only: OpenCV 5 prints harmless warnings when loading models.
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        self._detector = cv2.FaceDetectorYN.create(
            str(DETECTOR_MODEL), "", (320, 320), DEFAULT_DETECTION_SCORE
        )
        self._recognizer = cv2.FaceRecognizerSF.create(str(RECOGNIZER_MODEL), "")

    def detect(self, image: np.ndarray, score: float = DEFAULT_DETECTION_SCORE) -> list[Detection]:
        height, width = image.shape[:2]
        self._detector.setInputSize((width, height))
        self._detector.setScoreThreshold(float(score))
        _, rows = self._detector.detect(image)
        if rows is None:
            return []
        return [Detection(row) for row in rows]

    def embed(self, image: np.ndarray, detection: Detection) -> np.ndarray:
        """128 numbers describing a face, scaled to length 1."""
        aligned = self._recognizer.alignCrop(image, detection.row)
        vector = self._recognizer.feature(aligned).astype(np.float32).ravel().copy()
        return vector / max(float(np.linalg.norm(vector)), 1e-9)

    def observe_boxes(
        self, image: np.ndarray, templates: np.ndarray, rules: CameraRules
    ) -> list[tuple[Detection, FaceObs]]:
        """All faces in one picture, compared with the owner's templates."""
        frame_width = image.shape[1]
        observations = []
        for detection in self.detect(image, rules.detection_score):
            width = detection.box[2] / frame_width
            if width < rules.min_face_width:
                continue  # skip the costly recognition for far-away faces
            similarity = match(self.embed(image, detection), templates)
            frontal = detection.head_turn <= rules.max_head_turn
            observations.append((detection, FaceObs(similarity, width, frontal)))
        return observations

    def observe(self, image: np.ndarray, templates: np.ndarray, rules: CameraRules) -> list[FaceObs]:
        return [observation for _, observation in self.observe_boxes(image, templates, rules)]


def match(vector: np.ndarray, templates: np.ndarray) -> float:
    """Similarity to the owner: mean of the three closest stored samples.

    Using three, not one, stops a single odd enrolment sample from matching
    other people.
    """
    if templates.size == 0:
        return -1.0
    scores = np.sort(templates @ vector)
    return float(scores[-3:].mean())
