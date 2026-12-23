"""Description of every setting: the one source for ranges, labels and help.

Used by config validation, by the config.toml writer and by the GUI. Adding a
setting means: add the field in config.py, add an entry here (a test fails if
you forget), and use it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Setting:
    section: str
    key: str
    label: str
    help: str
    group: str  # heading in the GUI
    low: float | None = None
    high: float | None = None
    step: float = 1
    unit: str = ""
    advanced: bool = False
    camera_choice: str = ""  # "color"/"infrared": the GUI offers a camera list


def _camera(section: str, group: str, enabled_help: str) -> list[Setting]:
    return [
        Setting(section, "enabled", "Use this camera", enabled_help, group),
        Setting(section, "name_contains", "Which camera", "Keep (automatic) unless you have more than one such camera.", group,
                camera_choice=section),
        Setting(section, "owner_threshold", "Counts as you from",
                "Similarity needed to count as you. Higher is stricter.", group, 0.2, 0.9, 0.01),
        Setting(section, "stranger_threshold", "Counts as someone else below",
                "A clear face scoring lower than this is a stranger. Must not exceed the value above.",
                group, 0.0, 0.9, 0.01),
        Setting(section, "min_face_width", "Smallest face that counts",
                "Share of the picture width. Smaller faces (people far away) are ignored.",
                group, 0.02, 0.4, 0.01),
        Setting(section, "max_head_turn", "How far a head may turn",
                "Turned further than this, a face is 'unclear' and never 'stranger'. Higher allows more angle.",
                group, 0.1, 1.5, 0.05, advanced=True),
        Setting(section, "detection_score", "Face detector confidence",
                "How sure the detector must be that something is a face.", group, 0.4, 0.95, 0.05, advanced=True),
        Setting(section, "frames_per_check", "Pictures per check",
                "More is steadier but uses more processor time.", group, 1, 10, 1, advanced=True),
        Setting(section, "settle_s", "Camera warm-up",
                "Time for exposure to settle after the camera opens.", group, 0.0, 3.0, 0.1, "s", advanced=True),
    ]


SETTINGS: list[Setting] = [
    Setting("timing", "check_interval_s", "Time between checks",
            "While you are there. Longer means fewer camera blinks and slower locking.",
            "Timing", 1, 300, 1, "s"),
    Setting("timing", "recheck_interval_s", "Time between rechecks",
            "Used once something looks wrong.", "Timing", 0.5, 60, 0.5, "s"),
    Setting("timing", "grace_after_unlock_s", "Quiet time after unlock",
            "No checks right after start, unlock or wake-up.", "Timing", 5, 600, 5, "s"),
    Setting("lock", "smart_presence", "Stay unlocked while I am still there",
            "For a while after you were last recognised, turning away does not count: an unclear "
            "face, a person without a visible face, or keyboard and mouse use is enough. "
            "A clear stranger still locks.",
            "When to lock"),
    Setting("lock", "smart_hold_s", "For at most",
            "Counted from the last time you were recognised.", "When to lock", 10, 3600, 10, "s"),
    Setting("lock", "lock_on_empty_chair", "Lock when nobody is there",
            "Turn off when you need the screen to stay on: an empty chair then does not lock, and "
            "the screen does not time out. While you are away, one clear look at somebody else locks.",
            "When to lock"),
    Setting("lock", "checks_unclear_when_away", "Unclear face while I am away: checks to lock",
            "Only used when the option above is off. 1 is the most sensitive, but may also lock as "
            "you come back.", "When to lock", 1, 100),
    Setting("lock", "checks_person_when_away", "Hidden face while I am away: checks to lock",
            "Only used when 'Lock when nobody is there' is off: a person close by whose face cannot be "
            "seen. Raise it if a coat on the chair or people walking past lock the laptop.",
            "When to lock", 1, 100),
    Setting("lock", "checks_nobody", "Nobody there: checks to lock",
            "Empty chair.", "When to lock", 1, 100),
    Setting("lock", "checks_stranger", "Someone else: checks to lock",
            "A clear face that is not you, and you are not visible.", "When to lock", 1, 100),
    Setting("lock", "checks_uncertain", "Unclear face: checks to lock",
            "Turned away, bad light, partly hidden.", "When to lock", 1, 100),
    Setting("lock", "checks_spoof", "Possible photo: checks to lock",
            "'You' in colour but no face in infrared.", "When to lock", 1, 100),
    Setting("lock", "checks_blocked", "Camera covered or moved: checks to lock",
            "No face, and no camera sees the usual background any more. While an empty chair does not "
            "lock, this also counts for cameras that stop working.", "When to lock", 1, 100),
    Setting("lock", "require_ir_confirmation", "Infrared must also see a face",
            "Guards against your photo on a phone or monitor. Needs the infrared camera. "
            "Turn off if sunlight causes false alarms.",
            "When to lock"),
    Setting("lock", "lock_when_others_present", "Lock if someone is beside me",
            "Lock even though you are there too.", "When to lock"),
    Setting("lock", "checks_others_present", "Someone beside you: checks to lock",
            "Only used when the option above is on.", "When to lock", 1, 100),
    Setting("lock", "lock_when_camera_unavailable_after", "Camera not working: checks to lock",
            "0 means never lock, only warn. Other values lock after that many failed checks.",
            "When to lock", 0, 1000, advanced=True),
    Setting("lock", "lock_loop_protection", "Pause after repeated locking",
            "Stops you from being locked out again and again if recognition fails.", "Safety valve"),
    Setting("lock", "max_locks_in_window", "Locks that trigger the pause", "", "Safety valve", 2, 50,
            advanced=True),
    Setting("lock", "lock_window_s", "Counted within", "", "Safety valve", 30, 3600, 30, "s", advanced=True),
    Setting("lock", "pause_after_lock_loop_s", "Length of the pause", "", "Safety valve", 30, 7200, 30, "s",
            advanced=True),
    Setting("app", "require_windows_hello", "Ask for Windows Hello",
            "Before stopping or pausing protection, changing settings or training, turning off start "
            "with Windows, or clearing the log.", "Security"),
    Setting("app", "hello_remember_s", "Do not ask again for",
            "After a successful check. 0 asks every time.", "Security", 0, 600, 10, "s", advanced=True),
    Setting("app", "show_notifications", "Show pop-up messages",
            "Warnings such as 'camera unavailable' and test-mode results.", "App"),
    Setting("app", "log_every_check", "Log every check",
            "Also write quiet checks to the log. Useful while tuning.", "App", advanced=True),
    Setting("app", "samples_per_pose", "Training pictures per pose",
            "Per camera, in full training.", "App", 4, 20, advanced=True),
    *_camera("color", "Colour camera", "Turn this camera on or off. At least one must stay on."),
    *_camera("infrared", "Infrared camera",
             "Turn off if this PC has no infrared (Windows Hello face) camera. At least one must stay on."),
]

BY_KEY: dict[tuple[str, str], Setting] = {(s.section, s.key): s for s in SETTINGS}

# One-click starting points. Only these keys are changed.
PRESETS: dict[str, dict[tuple[str, str], object]] = {
    "Relaxed": {
        ("timing", "check_interval_s"): 10.0,
        ("timing", "recheck_interval_s"): 2.0,
        ("lock", "checks_nobody"): 5,
        ("lock", "checks_stranger"): 3,
        ("lock", "checks_uncertain"): 8,
        ("lock", "checks_spoof"): 5,
    },
    "Balanced": {
        ("timing", "check_interval_s"): 5.0,
        ("timing", "recheck_interval_s"): 1.5,
        ("lock", "checks_nobody"): 3,
        ("lock", "checks_stranger"): 2,
        ("lock", "checks_uncertain"): 5,
        ("lock", "checks_spoof"): 3,
    },
    "Strict": {
        ("timing", "check_interval_s"): 3.0,
        ("timing", "recheck_interval_s"): 1.0,
        ("lock", "checks_nobody"): 2,
        ("lock", "checks_stranger"): 1,
        ("lock", "checks_uncertain"): 3,
        ("lock", "checks_spoof"): 2,
    },
}
