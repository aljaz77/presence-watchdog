# PyInstaller build description. Run through packaging\build.ps1, not directly.
#
# One folder ("onedir", starts fast, no unpacking to a temp folder) with two
# programs that share the same libraries:
#   PresenceWatchdog.exe      no console: the app (default) and the watchdog (run)
#   PresenceWatchdog-cli.exe  console: status, check, stop, enroll, ...
# The winrt package brings its own PyInstaller hook; OpenCV and NumPy are covered
# by pyinstaller-hooks-contrib.

from pathlib import Path

HERE = Path(SPECPATH)
ROOT = HERE.parent

datas = [
    (str(ROOT / "models" / "face_detection_yunet_2023mar.onnx"), "models"),
    (str(ROOT / "models" / "face_recognition_sface_2021dec.onnx"), "models"),
    (str(ROOT / "models" / "object_detection_nanodet_2022nov.onnx"), "models"),
    (str(ROOT / "models" / "MODELS.md"), "models"),
    (str(HERE / "icon.ico"), "."),
]
hidden = [
    "presence_watchdog.gui.app",
    "win32timezone",
]
excluded = ["unittest", "pydoc_data", "test", "matplotlib", "PIL", "IPython", "pytest"]


VERSION_FILE = str(ROOT / "build" / "version_info.txt")  # written by build.ps1


def analysis():
    result = Analysis(
        [str(HERE / "entry.py")],
        pathex=[str(ROOT / "src")],
        datas=datas,
        hiddenimports=hidden,
        excludes=excluded,
        noarchive=False,
    )
    # OpenCV's FFmpeg plugin (30 MB, LGPL) is only for video files and
    # cv2.VideoCapture, which this program does not use (cameras go through WinRT).
    result.binaries = [b for b in result.binaries if "opencv_videoio_ffmpeg" not in b[0]]
    return result


app = analysis()
app_exe = EXE(
    PYZ(app.pure),
    app.scripts,
    exclude_binaries=True,
    name="PresenceWatchdog",
    icon=str(HERE / "icon.ico"),
    version=VERSION_FILE,
    console=False,
    upx=False,
)

cli = analysis()
cli_exe = EXE(
    PYZ(cli.pure),
    cli.scripts,
    exclude_binaries=True,
    name="PresenceWatchdog-cli",
    icon=str(HERE / "icon.ico"),
    version=VERSION_FILE,
    console=True,
    upx=False,
)

COLLECT(
    app_exe, app.binaries, app.datas,
    cli_exe, cli.binaries, cli.datas,
    name="Presence Watchdog",
    upx=False,
)
