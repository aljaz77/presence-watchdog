"""Run many real checks back to back and watch memory, handles and CPU time.

Looks for leaks from opening and closing the cameras thousands of times.
Never locks. Uses a random profile, so nothing about any face is kept.

    .venv\\Scripts\\python.exe tools\\soaktest.py [--checks 200]
"""

from __future__ import annotations

import argparse
import asyncio
import time
from collections import Counter

import numpy as np
import win32api
import win32process

from presence_watchdog.checker import run_check
from presence_watchdog.config import load_config
from presence_watchdog.faces import FaceEngine
from presence_watchdog.paths import CONFIG_FILE
from presence_watchdog.profile import new_profile


def usage() -> tuple[float, int]:
    process = win32api.GetCurrentProcess()
    memory = win32process.GetProcessMemoryInfo(process)["WorkingSetSize"] / 1e6
    import ctypes

    handles = ctypes.c_ulong()
    ctypes.windll.kernel32.GetProcessHandleCount(ctypes.c_void_p(-1), ctypes.byref(handles))
    return memory, handles.value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checks", type=int, default=200)
    total = parser.parse_args().checks
    config = load_config(CONFIG_FILE)
    engine = FaceEngine()
    rng = np.random.default_rng(0)
    fake = rng.normal(size=(8, 128)).astype(np.float32)
    fake /= np.linalg.norm(fake, axis=1, keepdims=True)
    profile = new_profile(list(fake), list(fake))

    verdicts: Counter = Counter()
    errors: Counter = Counter()
    cpu_start, wall_start = time.process_time(), time.monotonic()
    for number in range(1, total + 1):
        result = asyncio.run(run_check(config, engine, profile))
        verdicts[result.verdict.value] += 1
        errors.update(f"{k}: {v}" for k, v in result.errors.items())
        if number == 1 or number % 25 == 0:
            memory, handles = usage()
            print(f"check {number:4d}: memory {memory:6.1f} MB, handles {handles}", flush=True)
    cpu = time.process_time() - cpu_start
    wall = time.monotonic() - wall_start
    print(f"verdicts: {dict(verdicts)}")
    print(f"errors: {dict(errors) or 'none'}")
    per_check = cpu / total
    cycle = wall / total + config.timing.check_interval_s
    cores = win32api.GetSystemInfo()[5]
    print(f"CPU seconds per check: {per_check:.2f} (summed over cores); wall {wall / total:.2f}s")
    print(f"estimated average CPU while watching: {per_check / cycle / cores * 100:.1f}% of {cores} threads")


if __name__ == "__main__":
    main()
