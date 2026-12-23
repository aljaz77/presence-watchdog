# Guide for developers and AI agents

Read this first, then the file you need.

## What this is

A Windows tray program that locks the workstation when the enrolled owner is not
in front of the laptop, plus a desktop app to control it. Python 3.12, OpenCV
(YuNet + SFace, NanoDet for people without a visible face), WinRT MediaCapture for the colour and infrared cameras, pywin32
for the tray, tkinter for the app. Two separate processes: the **watchdog**
(`run`) and the **app** (`gui`).

## Where to look

| Need | File |
|---|---|
| User instructions | [README.md](README.md) |
| How the code fits together | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Why it is built this way | [docs/DECISIONS.md](docs/DECISIONS.md) |
| Measured camera behaviour, platform traps | [docs/HARDWARE.md](docs/HARDWARE.md) |
| What is and is not verified, tuning | [docs/TESTING.md](docs/TESTING.md) |
| Open work | [docs/ROADMAP.md](docs/ROADMAP.md) |
| History of the work | [docs/DEVLOG.md](docs/DEVLOG.md), [CHANGELOG.md](CHANGELOG.md) |
| Other products considered | [docs/RESEARCH.md](docs/RESEARCH.md) |
| Installer, portable build, icon | [packaging/](packaging/), "Packaged build" in ARCHITECTURE.md |
| Licences of bundled parts | [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) |

## Commands (from the project root, PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```
```powershell
.\.venv\Scripts\python.exe -m presence_watchdog run --dry-run --verbose
```
```powershell
.\.venv\Scripts\python.exe tools\probe_cameras.py
```
```powershell
.\.venv\Scripts\python.exe tools\selftest.py
```
```powershell
.\.venv\Scripts\python.exe tools\soaktest.py --checks 150
```
```powershell
.\.venv\Scripts\python.exe tools\persontest.py --rounds 10
```
```powershell
.\.venv\Scripts\python.exe tools\viewtest.py --rounds 12
```
```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build.ps1
```

Program commands: `gui`, `run [--dry-run] [--verbose]`, `check [--count N]`,
`enroll`, `stop`, `status`, `doctor`. The packaged build has
`PresenceWatchdog.exe` (no console, opens the app without arguments) and
`PresenceWatchdog-cli.exe` (console) with the same commands.

## Releases

1. Bump `__version__` in `src/presence_watchdog/__init__.py`; update the paper
   trail (below).
2. `packaging\build.ps1` (runs the tests; `-SkipTests` only if the one
   lock-state test cannot pass because Windows is locked). Output in `dist\`.
3. Commit, tag `v<version>`, push, then create a GitHub release with the setup
   .exe, the portable .zip and `SHA256SUMS.txt`.

The installer refuses to run while a watchdog or app is running (`AppMutex`). To
test the installer itself on a PC where the owner's watchdog runs, build a copy
with `ISCC /DNoAppMutex ... /O<scratch folder>`, install silently into a temp
folder with `/CURRENTUSER /DIR=...`, then uninstall it. Never publish that copy.

## Testing without touching the real setup

Set all three **before** importing the package or starting a process; child
processes inherit them:

| Variable | Redirects |
|---|---|
| `PRESENCE_WATCHDOG_DATA` | face profile, status file, logs |
| `PRESENCE_WATCHDOG_CONFIG` | `config.toml` |
| `PRESENCE_WATCHDOG_INSTANCE` | suffix for mutex, stop event and window class names |

Use a temporary folder and delete it afterwards: if you train in it with a real
camera, it holds real face data. Autostart and shortcuts are **not** redirected
by these; `startup.py` functions take a `folder` argument for tests. In GUI
automation, replace `tkinter.messagebox` functions, or a hidden dialog will block.
**The Windows Hello check is on by default, also in a fresh test config**: give
`App.gate` (or `auth.Gate`) a fake `verify`, or set `require_windows_hello =
false` in the test config, before triggering protected actions (including the
`stop` command). Never show a real Hello prompt without telling the owner first.
If you screenshot the app, capture only its window, and never the Training or
Live view pages while a camera runs (rule 1).

The five tools use the real cameras. One unit test
(`test_lock_state_is_readable`) expects an unlocked Windows desktop.

## Rules that must keep holding

1. **No pictures on disk, nothing over the network.** Not even for debugging.
   Print numbers instead, as `tools/` does.
2. **Never call the real `LockWorkStation` from a test or tool**, and do not run
   `run` without `--dry-run` unless the owner asked for it.
3. **Never handle the Windows password.** There is no unlock feature by design.
4. **Be honest when not protecting.** If checks cannot happen, the tray status
   must say so.
5. **A setting typo must stop the program**, not be ignored.
6. `policy.py` stays free of camera, OpenCV and Windows imports, and every
   behaviour change there comes with a test.
7. Cameras open in `SHARED_READ_ONLY` mode and close after each check. Do not
   hold them while Windows is locked: Windows Hello needs the infrared camera.
8. `data/` is private and git-ignored. Do not read, copy or commit it without
   the owner's permission. The same goes for `%LOCALAPPDATA%\Presence Watchdog`
   (an installed copy's data) and the owner's `config.toml`. The repository is
   public: nothing personal goes into commits or docs.
9. Ask the owner before downloading or installing anything, and before changing
   autostart or other Windows settings. (The owner using a switch in the app is
   their own choice; code must not flip it for them.)
10. The app must never claim protection it cannot see: state comes from the
    mutex first, then the status file (`gui/home.py: describe_state`).
11. Adding samples to a profile goes through `trainer.resemblance`, and the
    warning's default answer stays "No".
12. Every `Config` field has an entry in `settings_schema.py` (a test checks it).
    Old config files and old profiles must keep loading.
13. Any new action that weakens protection goes through the Hello check
    (`App.authorize` in the app, `TrayIcon._guarded` in the tray, `_allowed` in
    the command line), and gets a scenario in `tests/gate_scenarios.py`.
14. Never add a hidden way around that check (environment variable, flag).

## Leaving a paper trail

With each change: add to `CHANGELOG.md`, add an entry to `docs/DEVLOG.md` (what,
why, how verified, what is left), record design choices in `docs/DECISIONS.md`,
and move items between `docs/TESTING.md` and `docs/ROADMAP.md` as their status
changes. Write "not tested" when something is not tested.

## Traps already hit

- OpenCV 5.0 has no `cv2.setLogLevel`; use `cv2.utils.logging.setLogLevel`.
- `win32con` has no `IDI_SHIELD`; the number is 32518.
- `cv2.VideoCapture` is not used because it does not normally reach the Windows
  Hello infrared camera.
- The infrared camera alternates lit and dark frames. Use `lit_frames()`.
- `option_add("*Font", ...)` silently overrides the fonts of ttk styles.
- In Tk, the mouse wheel changes `ttk.Spinbox` and `ttk.Combobox` values. Those
  class bindings are removed in `gui/app.py`; keep it that way.
- Tk is main-thread only: workers use `App.post`.
- Never probe "is it running" by creating the mutex; open it (`winsys.is_running`).
- Opening a camera failed once with "cannot find the path specified" and worked
  right after. `CameraStream` retries once.
- Two processes must not rotate one log file: the app logs to `app.log`.
- A short-lived `tk.Variable` can be garbage-collected on a worker thread, which
  raises "main thread is not in main loop". Keep Tk variables long-lived.
- `App.authorize` waits inside a nested event loop: never call it from an
  `App.post` callback (that would stall the queue it came from); use `after`.
- Running a long `python - <<EOF` command through the Bash tool failed twice with
  a quoting error here. Write a script file and run it.
- pywinrt package versions use an epoch (`4!10.0...`); quote them in shells.
- `.venv` was made with `--system-site-packages`: OpenCV, NumPy and pywin32 come
  from the user's Python 3.12, the `winrt-*` packages live in `.venv`.
  Upgrading packages in the global Python can therefore affect this program.
- `src/` is on the path through a `.pth` file that holds an absolute path.
  Re-run `setup.ps1` after moving the folder.
- PyInstaller warns "missing module named winrt....MediaCapture..." and similar:
  those are class names, not modules; the winrt package's own hook handles it.
- Windows' Controlled folder access can block Inno Setup from writing below
  Documents ("Access is denied"; Defender event 1123). `build.ps1` therefore lets
  it write to a temp folder. Do not change that Windows setting.
- Process starts and shortcuts must go through `control.launcher()`, never
  `sys.executable` directly: in the packaged build that is the console or
  window-less .exe, not Python.
- The owner's source copy and an installed copy share shortcut file names
  ("Presence Watchdog.lnk") and mutex names. Check where a shortcut points
  before deleting it.
- Windows may be locked while you work (the owner's watchdog locks it when they
  leave). Then `test_lock_state_is_readable` fails and cameras must not be used
  (rule 7). LogonUI.exe running means locked.
