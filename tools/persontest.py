"""Try person detection with the real cameras. Prints numbers; saves nothing.

Turn away, lean back or leave the chair while it runs and compare the scores.

    .venv\\Scripts\\python.exe tools\\persontest.py [--rounds 10]
"""

from __future__ import annotations

import argparse
import asyncio
import time

from presence_watchdog.cameras import COLOR, INFRARED, grab_burst
from presence_watchdog.config import Config
from presence_watchdog.faces import FaceEngine
from presence_watchdog.persons import MIN_SCORE, MIN_WIDTH, PersonDetector


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=10)
    rounds = parser.parse_args().rounds
    config = Config()
    faces, persons = FaceEngine(), PersonDetector()
    print(f"A person counts from score {MIN_SCORE} and width {MIN_WIDTH}.")
    for number in range(1, rounds + 1):
        parts = []
        for kind, rules in ((COLOR, config.color), (INFRARED, config.infrared)):
            try:
                frames = await grab_burst(kind, rules.name_contains, rules.frames_per_check, rules.settle_s)
            except Exception as error:
                parts.append(f"{kind}: {type(error).__name__}: {error}")
                continue
            with_face = sum(bool(faces.detect(f.image)) for f in frames)
            started = time.perf_counter()
            found = [persons.best(f.image) for f in frames]
            each = (time.perf_counter() - started) / len(frames) * 1000
            seen = " ".join(f"{p.score:.2f}/{p.width:.2f}" if p else "-" for p in found)
            parts.append(f"{kind}: face {with_face}/{len(frames)}, person score/width {seen} ({each:.0f} ms each)")
        print(f"{number:2} {time.strftime('%H:%M:%S')} | " + " | ".join(parts), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
