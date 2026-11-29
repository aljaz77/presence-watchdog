"""Command-line enrolment with an OpenCV preview window.

The GUI's Training page does the same and more; this stays as a fallback.
"""

from __future__ import annotations

import asyncio

import cv2
import numpy as np

from .config import Config
from .faces import FaceEngine
from .paths import PROFILE_BACKUP_FILE, PROFILE_FILE
from .profile import new_profile, save_profile
from .trainer import (
    FULL_POSES,
    MIN_SAMPLES_NEW,
    Cancelled,
    Update,
    capture_samples,
    consistency,
    drop_thin_cameras,
)

_WINDOW = "Presence Watchdog - enrolment (Esc cancels)"


def run_enrolment(config: Config) -> int:
    engine = FaceEngine()
    print("Sit as you normally do. Only you should be in view. A window will open.")
    stop = False

    def show(update: Update) -> None:
        nonlocal stop
        image = update.image
        scale = 960 / image.shape[1]
        view = cv2.flip(cv2.resize(image, (960, int(image.shape[0] * scale))), 1)  # mirror
        if update.box:
            x, y, w, h = (int(v * scale) for v in update.box)
            cv2.rectangle(view, (960 - x - w, y), (960 - x, y + h), (0, 200, 0), 2)
        progress = "   ".join(f"{k}: {v}/{update.wanted}" for k, v in update.taken.items())
        state = f"Get ready... {update.countdown:.0f}" if update.countdown else progress
        lines = [f"Step {update.step}/{update.steps}: {update.pose}", state, update.problem]
        for index, line in enumerate(lines):
            origin = (20, 36 + index * 34)
            cv2.putText(view, line, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 5, cv2.LINE_AA)
            cv2.putText(view, line, origin, cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.imshow(_WINDOW, view)
        key = cv2.waitKey(1) & 0xFF
        if key == 27 or cv2.getWindowProperty(_WINDOW, cv2.WND_PROP_VISIBLE) < 1:
            stop = True

    try:
        samples = asyncio.run(
            capture_samples(
                config, engine, FULL_POSES, config.app.samples_per_pose, show,
                cancelled=lambda: stop, on_message=print,
            )
        )
    except Cancelled:
        print("Cancelled. Nothing was saved or changed.")
        return 1
    finally:
        cv2.destroyAllWindows()

    minimum = min(MIN_SAMPLES_NEW, config.app.samples_per_pose * len(FULL_POSES))
    for kind in drop_thin_cameras(samples, minimum):
        print(f"WARNING: too few {kind} samples; {kind} will not be used.")
    if not any(samples.values()):
        print("Not enough samples. Nothing was saved. Try again with better light.")
        return 1

    save_profile(new_profile(samples["color"], samples["infrared"]), PROFILE_FILE, PROFILE_BACKUP_FILE)
    print(f"\nSaved (encrypted, numbers only): {PROFILE_FILE}")
    for kind, vectors in samples.items():
        result = consistency(vectors)
        if result is None:
            print(f"  {kind}: not enrolled")
            continue
        median, lowest = result
        limit = config.get(kind, "owner_threshold")
        print(
            f"  {kind}: {len(vectors)} samples, self-similarity median {median:.2f}, "
            f"lowest {lowest:.2f} (needs {limit:.2f} to count as you)"
        )
    return 0
