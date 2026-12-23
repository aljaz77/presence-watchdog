"""Health and permission checks. Reads Windows settings; never changes them.

Windows does not let a program grant itself camera or notification access, so
for each problem we name the Settings page where the user can fix it.
"""

from __future__ import annotations

import hashlib
import winreg
from dataclasses import dataclass

from .cameras import COLOR, INFRARED, list_cameras
from .config import Config
from .paths import DETECTOR_MODEL, PERSON_MODEL, PROFILE_FILE, RECOGNIZER_MODEL

OK, WARN, FAIL = "ok", "warn", "fail"

CAMERA_SETTINGS = "ms-settings:privacy-webcam"
NOTIFICATION_SETTINGS = "ms-settings:notifications"
STARTUP_SETTINGS = "ms-settings:startupapps"

_CONSENT = r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"
_LOCK_POLICY = r"Software\Microsoft\Windows\CurrentVersion\Policies\System"
_TOASTS = r"Software\Microsoft\Windows\CurrentVersion\PushNotifications"

MODEL_HASHES = {
    DETECTOR_MODEL: "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    RECOGNIZER_MODEL: "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    PERSON_MODEL: "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186",
}


@dataclass
class Check:
    name: str
    state: str  # OK, WARN or FAIL
    detail: str
    settings_uri: str = ""


def _read(root, key: str, value: str):
    try:
        with winreg.OpenKey(root, key) as handle:
            return winreg.QueryValueEx(handle, value)[0]
    except OSError:
        return None


def camera_permission(read=_read) -> Check:
    name = "Windows allows camera access"
    switches = (
        (winreg.HKEY_LOCAL_MACHINE, _CONSENT, "Camera access (for this computer)"),
        (winreg.HKEY_CURRENT_USER, _CONSENT, "Let apps access your camera"),
        (winreg.HKEY_CURRENT_USER, _CONSENT + r"\NonPackaged", "Let desktop apps access your camera"),
    )
    off = [label for root, key, label in switches if read(root, key, "Value") == "Deny"]
    if off:
        return Check(name, FAIL, "Switched off: " + "; ".join(off), CAMERA_SETTINGS)
    return Check(name, OK, "No camera privacy switch is off.", CAMERA_SETTINGS)


def lock_permitted(read=_read) -> Check:
    name = "Windows allows locking"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        if read(root, _LOCK_POLICY, "DisableLockWorkstation") == 1:
            return Check(name, FAIL, "A system policy disables locking. Ask your administrator.")
    return Check(name, OK, "No policy blocks locking.")


def notifications(read=_read) -> Check:
    name = "Pop-up messages"
    if read(winreg.HKEY_CURRENT_USER, _TOASTS, "ToastEnabled") == 0:
        return Check(
            name, WARN,
            "Windows notifications are off, so warnings such as 'camera unavailable' will not show.",
            NOTIFICATION_SETTINGS,
        )
    return Check(
        name, OK, "Windows notifications are on. Do Not Disturb can still hide them.", NOTIFICATION_SETTINGS
    )


def models() -> Check:
    name = "Recognition models"
    for path, expected in MODEL_HASHES.items():
        if not path.exists():
            return Check(name, FAIL, f"Missing: {path.name} (see models\\MODELS.md)")
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        if digest.hexdigest() != expected:
            return Check(name, FAIL, f"Changed or damaged: {path.name}")
    return Check(name, OK, "All models are present and unchanged.")


async def cameras(config: Config) -> list[Check]:
    try:
        found = await list_cameras()
    except Exception as error:
        return [Check("Cameras", FAIL, f"Could not list cameras: {error}", CAMERA_SETTINGS)]
    result = []
    for kind, label in ((COLOR, "Colour camera"), (INFRARED, "Infrared camera")):
        rules = getattr(config, kind)
        names = found.get(kind, [])
        wanted = rules.name_contains.lower()
        if not rules.enabled:
            detail = "Switched off in Settings."
            if kind == INFRARED:
                detail += " Colour only: a photo of you on a phone or screen is not recognised as a photo."
            result.append(Check(label, WARN, detail))
        elif not any(wanted in n.lower() for n in names):
            what = f"matching '{rules.name_contains}'" if wanted else "of this type"
            detail = f"No camera {what} found."
            if kind == INFRARED and not names:
                detail += (" If this PC has no infrared (Windows Hello face) camera, switch "
                           "'Use this camera' off under Infrared camera in Settings.")
            result.append(Check(label, FAIL, detail))
        else:
            result.append(Check(label, OK, "Found: " + ", ".join(names)))
    return result


def face_profile() -> Check:
    if PROFILE_FILE.exists():
        return Check("Face training", OK, "A face profile exists.")
    return Check("Face training", FAIL, "No face profile yet. Use the Training page.")
