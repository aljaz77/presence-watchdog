"""Every file location used by the program, in one place.

Three layouts:
- Source checkout: everything next to the project (models/, config.toml, data/).
- Installed .exe: program files in the install folder; settings and private data
  in %LOCALAPPDATA%\\Presence Watchdog (survives updates and uninstall).
- Portable .exe: a file named portable.txt next to the .exe keeps settings and
  data next to it instead.

Three environment variables let tests run a completely separate copy that cannot
touch the real face profile, settings or running watchdog:
PRESENCE_WATCHDOG_DATA, PRESENCE_WATCHDOG_CONFIG, PRESENCE_WATCHDOG_INSTANCE.
"""

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))  # running from the PyInstaller .exe
APP_EXE = "PresenceWatchdog.exe"  # the window-less program in a packaged build

if FROZEN:
    ROOT = Path(sys.executable).resolve().parent
    _BUNDLE = Path(getattr(sys, "_MEIPASS", ROOT))
    MODELS = _BUNDLE / "models"
    ICON = _BUNDLE / "icon.ico"
    PORTABLE = (ROOT / "portable.txt").exists()
    _local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    HOME = ROOT if PORTABLE else Path(_local) / "Presence Watchdog"
else:
    ROOT = Path(__file__).resolve().parents[2]
    MODELS = ROOT / "models"
    ICON = ROOT / "packaging" / "icon.ico"
    PORTABLE = False
    HOME = ROOT

DETECTOR_MODEL = MODELS / "face_detection_yunet_2023mar.onnx"
RECOGNIZER_MODEL = MODELS / "face_recognition_sface_2021dec.onnx"
PERSON_MODEL = MODELS / "object_detection_nanodet_2022nov.onnx"
CONFIG_FILE = Path(os.environ.get("PRESENCE_WATCHDOG_CONFIG") or HOME / "config.toml")

# Private, machine-specific data. Ignored by git.
DATA = Path(os.environ.get("PRESENCE_WATCHDOG_DATA") or HOME / "data")
PROFILE_FILE = DATA / "owner_profile.bin"
PROFILE_BACKUP_FILE = DATA / "owner_profile.backup.bin"
STATUS_FILE = DATA / "status.json"
LOG_FILE = DATA / "logs" / "watchdog.log"

# Suffix for the names of Windows objects (mutex, events, window classes).
INSTANCE = os.environ.get("PRESENCE_WATCHDOG_INSTANCE", "")
