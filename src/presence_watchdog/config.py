"""Settings. Defaults live here; config.toml overrides them.

Unknown or mistyped keys raise an error on purpose: a silently ignored setting in
a screen-locking tool is worse than a failed start. Allowed ranges come from
settings_schema.py.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from .settings_schema import BY_KEY, SETTINGS


@dataclass
class Timing:
    check_interval_s: float = 3.0  # pause between checks while all is well
    recheck_interval_s: float = 1.0  # pause after a suspicious check
    grace_after_unlock_s: float = 20.0  # no checks right after unlock or start


@dataclass
class LockRules:
    # Number of consecutive checks of one kind needed to lock.
    # Defaults since 0.4.0 come from the owner's tuned settings (DECISIONS D27).
    checks_nobody: int = 2
    checks_stranger: int = 1
    checks_uncertain: int = 3
    checks_spoof: int = 2
    checks_blocked: int = 2  # covered lens or a completely different view
    checks_others_present: int = 3
    lock_on_empty_chair: bool = True  # off: stay unlocked with the screen on
    checks_unclear_when_away: int = 1  # with the above off, once the chair is empty
    checks_person_when_away: int = 2  # ... for a person without a visible face
    smart_presence: bool = False  # forgive unclear checks shortly after seeing you
    smart_hold_s: float = 120.0  # ... for at most this long
    lock_when_others_present: bool = False  # owner AND someone else visible
    require_ir_confirmation: bool = True  # colour match must also be a face in IR
    lock_when_camera_unavailable_after: int = 0  # 0 = warn only (see DECISIONS D8)
    # Safety valve: after this many locks inside the window, pause for a while.
    # Only someone who can unlock Windows can trigger it repeatedly.
    lock_loop_protection: bool = True
    max_locks_in_window: int = 3
    lock_window_s: float = 300.0
    pause_after_lock_loop_s: float = 600.0


@dataclass
class AppOptions:
    show_notifications: bool = True
    log_every_check: bool = False
    samples_per_pose: int = 6
    require_windows_hello: bool = True  # before actions that weaken protection
    hello_remember_s: float = 60.0  # do not ask again for this long


@dataclass
class CameraRules:
    enabled: bool = True
    name_contains: str = ""  # pick a camera by part of its name; "" = first of its kind
    owner_threshold: float = 0.60  # similarity at or above this is the owner
    stranger_threshold: float = 0.50  # clear face below this is someone else
    min_face_width: float = 0.10  # fraction of frame width; smaller faces are ignored
    max_head_turn: float = 0.35  # nose offset / eye distance still counted as frontal
    detection_score: float = 0.7
    frames_per_check: int = 4
    settle_s: float = 0.8  # time for auto exposure after the camera opens


def _default_color() -> CameraRules:
    return CameraRules()


def _default_infrared() -> CameraRules:
    # Infrared needs less warm-up. Until 0.3.0 it also had a lower "stranger"
    # limit; tuning on the first laptop showed the same limits work (D27).
    return CameraRules(settle_s=0.3)


@dataclass
class Config:
    timing: Timing = field(default_factory=Timing)
    lock: LockRules = field(default_factory=LockRules)
    app: AppOptions = field(default_factory=AppOptions)
    color: CameraRules = field(default_factory=_default_color)
    infrared: CameraRules = field(default_factory=_default_infrared)

    def get(self, section: str, key: str):
        return getattr(getattr(self, section), key)

    def set(self, section: str, key: str, value) -> None:
        _apply(getattr(self, section), {key: value}, section)


def _apply(target, values: dict, where: str) -> None:
    known = {f.name for f in fields(target)}
    for key, value in values.items():
        if key not in known:
            raise ValueError(f"Unknown setting [{where}] {key}")
        current = getattr(target, key)
        if isinstance(current, bool):
            ok = isinstance(value, bool)
        elif isinstance(current, int):
            ok = isinstance(value, int) and not isinstance(value, bool)
        elif isinstance(current, float):
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        else:
            ok = isinstance(value, type(current))
        if not ok:
            raise ValueError(f"Wrong type for [{where}] {key}: {value!r}")
        setattr(target, key, type(current)(value))


def load_config(path: Path) -> Config:
    config = Config()
    if path.exists():
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        sections = {f.name for f in fields(config)}
        for section, values in data.items():
            if section not in sections:
                raise ValueError(f"Unknown section [{section}] in {path.name}")
            _apply(getattr(config, section), values, section)
    validate(config)
    return config


def validate(config: Config) -> None:
    for setting in SETTINGS:
        if setting.low is None:
            continue
        value = config.get(setting.section, setting.key)
        if not setting.low <= value <= setting.high:  # also rejects NaN
            raise ValueError(
                f"{setting.label} ([{setting.section}] {setting.key}) must be between "
                f"{setting.low:g} and {setting.high:g}, not {value:g}"
            )
    for label, camera in (("Colour camera", config.color), ("Infrared camera", config.infrared)):
        if camera.stranger_threshold > camera.owner_threshold:
            raise ValueError(
                f"{label}: the 'someone else' limit (stranger_threshold) must not be "
                f"higher than the 'counts as you' limit (owner_threshold)"
            )
    if not (config.color.enabled or config.infrared.enabled):
        raise ValueError("At least one camera must be enabled")


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        # JSON string escapes are valid in TOML basic strings.
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
    if isinstance(value, float):
        return repr(round(value, 4))
    return str(value)


def render_toml(config: Config) -> str:
    lines = [
        "# Presence Watchdog settings.",
        "# The app rewrites this file when you save. A running watchdog applies",
        "# changes by itself. A misspelled or out-of-range setting is rejected.",
    ]
    for section_field in fields(config):
        section = section_field.name
        lines += ["", f"[{section}]"]
        for item in fields(getattr(config, section)):
            setting = BY_KEY[(section, item.name)]
            limits = "" if setting.low is None else f" ({setting.low:g} to {setting.high:g})"
            lines.append(f"# {setting.label}{limits}. {setting.help}".rstrip())
            lines.append(f"{item.name} = {_toml_value(config.get(section, item.name))}")
    return "\n".join(lines) + "\n"


def save_config(config: Config, path: Path) -> None:
    """Validate, then replace the file in one step. Keeps the old one as .bak."""
    validate(config)
    text = render_toml(config)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    try:
        if load_config(temporary) != config:
            raise ValueError("Internal error: the saved settings would not read back correctly")
        if path.exists():
            path.with_name(path.name + ".bak").write_bytes(path.read_bytes())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
