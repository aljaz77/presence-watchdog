"""Try covered-camera detection with the real cameras. Prints numbers; saves
nothing and never locks.

Leave the view alone for a few rounds, then cover the lens, hold a picture in
front of it, tilt the lid, or switch the light off.

    .venv\\Scripts\\python.exe tools\\viewtest.py [--rounds 12] [--simulate]

--simulate also judges made-up covers, computed in memory from the real view.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import time

import cv2
import numpy as np

from presence_watchdog.cameras import COLOR, INFRARED, grab_burst
from presence_watchdog.config import Config
from presence_watchdog.view import BLOCK_DETAIL, MIN_DETAILED, MIN_UNCHANGED, CameraView


def text(report) -> str:
    unchanged = "  - " if report.unchanged is None else f"{report.unchanged:.2f}"
    word = "BLIND" if report.blind else "CHANGED" if report.changed else "ok"
    return f"detail {report.detailed:.2f} unchanged {unchanged} {word}"


def covers(images):
    rng = np.random.default_rng(0)

    def noisy(image, sigma):
        return np.clip(image + rng.normal(0, sigma, image.shape), 0, 255).astype(np.uint8)

    def each(change):
        return [change(i.astype(np.float32)) for i in images]

    yield "black, sensor noise", each(lambda i: noisy(np.zeros_like(i), 12))
    yield "finger (bright blur)", each(lambda i: noisy(cv2.GaussianBlur(i, (0, 0), i.shape[1] / 12) * 0.5 + 90, 6))
    yield "tilted/other scene (mirrored upside down)", each(lambda i: i[::-1, ::-1].astype(np.uint8))
    yield "light dimmed to a third", each(lambda i: noisy(i / 3, 4))
    yield "light dimmed to a tenth", each(lambda i: noisy(i / 10, 4))
    yield "moved by 1% of the width", each(lambda i: np.roll(i, i.shape[1] // 100, 1).astype(np.uint8))

    def person(i):
        w = i.shape[1]
        i[:, int(w * 0.25):int(w * 0.72)] = 60
        return i.astype(np.uint8)

    yield "middle half hidden", each(person)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--simulate", action="store_true")
    args = parser.parse_args()
    config = Config()
    views = {COLOR: CameraView(), INFRARED: CameraView()}
    print(f"blind below {MIN_DETAILED} (block limit {BLOCK_DETAIL}), changed below {MIN_UNCHANGED}")
    for number in range(1, args.rounds + 1):
        line, latest = [], {}
        for kind, rules in ((COLOR, config.color), (INFRARED, config.infrared)):
            try:
                frames = await grab_burst(kind, rules.name_contains, rules.frames_per_check, rules.settle_s)
            except Exception as error:
                line.append(f"{kind}: {type(error).__name__}: {error}")
                continue
            latest[kind] = [f.image for f in frames]
            level = np.mean([i.mean() for i in latest[kind]])
            line.append(f"{kind}: brightness {level:3.0f} {text(views[kind].look(latest[kind]))}")
        print(f"{number:2} {time.strftime('%H:%M:%S')} | " + " | ".join(line), flush=True)
    if args.simulate:
        for kind, images in latest.items():
            for name, changed in covers(images):
                print(f"   {kind:8} {name}: {text(copy.deepcopy(views[kind]).look(changed))}")


if __name__ == "__main__":
    asyncio.run(main())
