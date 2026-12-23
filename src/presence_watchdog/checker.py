"""One presence check: look through both cameras and return a verdict."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from .cameras import COLOR, INFRARED, grab_burst
from .config import CameraRules, Config
from .faces import FaceEngine
from .persons import PersonFinder
from .policy import CameraReport, Verdict, fuse, summarize
from .profile import OwnerProfile


@dataclass
class CheckResult:
    verdict: Verdict
    color: CameraReport
    infrared: CameraReport
    errors: dict[str, str]
    person: bool = False  # nobody's face, but somebody is there

    def summary(self) -> str:
        def one(name: str, report: CameraReport) -> str:
            if not report.available:
                return f"{name}: off ({self.errors.get(name, 'disabled')})"
            if report.best_similarity is None:
                return f"{name}: no face"
            flags = [
                label
                for label, on in (("owner", report.owner), ("stranger", report.stranger))
                if on
            ]
            return f"{name}: best={report.best_similarity:.2f} {'+'.join(flags) or 'unsure'}"

        person = " | a person without a visible face" if self.person else ""
        return f"{self.verdict.value} | {one(COLOR, self.color)} | {one(INFRARED, self.infrared)}{person}"


async def run_check(
    config: Config, engine: FaceEngine, profile: OwnerProfile, persons: PersonFinder | None = None
) -> CheckResult:
    errors: dict[str, str] = {}

    async def capture(kind: str, rules: CameraRules):
        # A camera without enrolled samples cannot recognise anyone: leave it
        # out, or the owner would look like a stranger to it.
        if not rules.enabled:
            return []
        if len(profile.templates(kind)) == 0:
            errors[kind] = "no enrolled samples"
            return []
        try:
            return await grab_burst(kind, rules.name_contains, rules.frames_per_check, rules.settle_s)
        except Exception as error:
            errors[kind] = f"{type(error).__name__}: {error}".strip(": ")
            return []

    color_frames, infrared_frames = await asyncio.gather(
        capture(COLOR, config.color), capture(INFRARED, config.infrared)
    )

    def report(kind: str, rules: CameraRules, frames) -> CameraReport:
        templates = profile.templates(kind)
        seen = [engine.observe(f.image, templates, rules) for f in frames]
        return summarize(seen, rules)

    color = report(COLOR, config.color, color_frames)
    infrared = report(INFRARED, config.infrared, infrared_frames)
    verdict = fuse(color, infrared, config.lock)
    # Only smart presence uses this, and only when there is no face to go by.
    person = False
    if persons is not None and config.lock.smart_presence and verdict is Verdict.NOBODY:
        person = any(persons.present([f.image for f in frames]) for frames in (color_frames, infrared_frames))
    return CheckResult(verdict, color, infrared, errors, person)
