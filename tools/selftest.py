"""Live end-to-end test with the real cameras. Never locks; saves nothing.

Whoever sits in front of the laptop is the test subject. A temporary profile is
built in memory from their face and thrown away when the script ends.

    .venv\\Scripts\\python.exe tools\\selftest.py [--rounds 20]
"""

from __future__ import annotations

import argparse
import asyncio
import time
from collections import Counter

import numpy as np
import win32api
import win32process

from presence_watchdog.cameras import COLOR, INFRARED, grab_burst
from presence_watchdog.checker import run_check
from presence_watchdog.config import load_config
from presence_watchdog.faces import FaceEngine
from presence_watchdog.paths import CONFIG_FILE
from presence_watchdog.profile import new_profile


def memory_mb() -> float:
    info = win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())
    return info["WorkingSetSize"] / 1e6


async def temporary_samples(config, engine, rounds: int) -> dict[str, list]:
    samples = {COLOR: [], INFRARED: []}
    for _ in range(rounds):
        for kind, rules in ((COLOR, config.color), (INFRARED, config.infrared)):
            for frame in await grab_burst(kind, rules.name_contains, 3, rules.settle_s):
                faces = engine.detect(frame.image)
                if len(faces) == 1:
                    samples[kind].append(engine.embed(frame.image, faces[0]))
    return samples


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=20)
    rounds = parser.parse_args().rounds
    config = load_config(CONFIG_FILE)
    engine = FaceEngine()

    print("1) Building a temporary in-memory profile...")
    samples = asyncio.run(temporary_samples(config, engine, 4))
    for kind, vectors in samples.items():
        print(f"   {kind}: {len(vectors)} samples")
    owner = new_profile(samples[COLOR], samples[INFRARED])

    rng = np.random.default_rng(0)
    fake = rng.normal(size=(8, 128)).astype(np.float32)
    fake /= np.linalg.norm(fake, axis=1, keepdims=True)
    somebody_else = new_profile(list(fake), list(fake))

    for title, profile, count in (
        ("2) Profile = you (expect 'owner')", owner, rounds),
        ("3) Profile = random numbers, so you are a stranger (expect 'stranger')", somebody_else, 5),
    ):
        print(title)
        verdicts, times, scores, errors = Counter(), [], {COLOR: [], INFRARED: []}, Counter()
        memory_start = memory_mb()
        for number in range(count):
            started = time.monotonic()
            result = asyncio.run(run_check(config, engine, profile))
            times.append(time.monotonic() - started)
            verdicts[result.verdict.value] += 1
            for kind, report in ((COLOR, result.color), (INFRARED, result.infrared)):
                if report.best_similarity is not None:
                    scores[kind].append(report.best_similarity)
            for kind, text in result.errors.items():
                errors[f"{kind}: {text}"] += 1
            if number < 3:
                print(f"   {result.summary()}")
            time.sleep(0.5)
        print(f"   verdicts: {dict(verdicts)}")
        print(f"   seconds per check: median {np.median(times):.2f}, worst {max(times):.2f}")
        for kind, values in scores.items():
            if values:
                print(
                    f"   {kind} similarity: min {min(values):.2f}, median {np.median(values):.2f},"
                    f" max {max(values):.2f}  ({len(values)}/{count} checks had a face)"
                )
        print(f"   memory MB: {memory_start:.0f} -> {memory_mb():.0f}")
        if errors:
            print(f"   camera errors: {dict(errors)}")


if __name__ == "__main__":
    main()
