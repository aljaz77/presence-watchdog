# Development log

## 2026-12-23: covered camera and hidden face, version 0.5.1

**Report.** The owner covered the camera with *Lock when nobody is there* off:
somebody else could then use the PC.

**Done.** `view.py`, verdict `camera_blocked`, `checks_blocked` (D36). Also closed:
covering the lens and typing under *Stay unlocked while I am still there*, and
cameras that are cut off while an empty chair is allowed. A startup test read the
real Task Manager switch and failed when that was off; it no longer does.

**Hidden faces** (D37), after asking the owner: a person without a visible face now
locks while the owner is away.

**Verified.** 154 unit tests; real cameras with the normal view and simulated covers.

Released as 0.5.1 at the owner's request.

**Left to do.** Really covering the lens and the other unverified items (TESTING.md).

## 2026-12-23: smart presence and empty chair options

**Request.** Do not lock while the owner is there but turned away and briefly not
recognised; and an option not to lock for an empty chair while still locking for an
unknown person.

**Done.** `smart_presence`, `smart_hold_s` and `lock_on_empty_chair` in `[lock]`,
decided in `policy.LockPolicy`; `winsys.seconds_since_input`; status text (D32, D33).

**Added on request.** With the empty chair ignored: screen timeout held off, and
stricter, faster checks once the chair is empty (D34). Found while doing it: Home
still promised to lock an empty chair; fixed.

**Person detection** (D35). NanoDet downloaded with the owner's approval, SHA-256
checked against the repository. Traps: OpenCV 5.0 returns its outputs in another
order than the sample code expects, so they are matched by shape; and this file has
three output levels, not the four in the sample code.

**Verified.** 137 unit tests. Person detection measured with both cameras, facing
the screen only.

**Version 0.5.0 built** and released on GitHub at the owner's request. Controlled folder access blocked Inno
Setup from writing to `dist\`; `build.ps1` now goes through a temp folder.

**Left to do.** The unverified items in TESTING.md.

## 2026-11-29: defaults, colour only, installer, GitHub, version 0.4.0 (built with Claude Code)

**Request.** The owner found the defaults too lenient and sent the settings that
work for them; asked for an option for PCs without an infrared camera; then a
standalone installer or portable program, updated docs, and everything except
private files on GitHub with the installer as a release.

**Owner's choices:** GPL-3.0; commits with the GitHub no-reply address; trim
personal details from the docs; download Inno Setup and the GitHub CLI if needed.
Inno Setup 6.7.3 turned out to be installed already, so nothing was downloaded
for it. PyInstaller 6.21 was already present.

**Done**
1. Defaults set to the owner's settings (D27). Policy tests now pin their own
   numbers.
2. Colour only (D28): first-start offer, help and health-check texts, status and
   Home page say when one camera is off or failing.
3. Packaging (D29): frozen-aware paths, `control.launcher()`, `doctor` command,
   icon, PyInstaller spec, Inno Setup script, `build.ps1`, licence notices.
4. Docs trimmed and updated; LICENSE (GPL-3.0 text, SHA-256 matches the FSF
   file); `.gitignore` extended.

**Found while testing:** the owner's own source copy has Start with Windows and
a desktop shortcut with the same file name the installer uses. The first
uninstaller design deleted such shortcuts by name; changed to delete only those
pointing into its install folder, then verified the owner's shortcuts survived
a test uninstall. The real installer refused to run because the owner's watchdog
was running (intended); the install test used a `/DNoAppMutex` build.

**Published:** git push with the owner's GitHub CLI sign-in (used for that push
only, git settings unchanged), tag `v0.4.0`, release with the setup .exe,
portable zip and `SHA256SUMS.txt`.

**Not done or not verified:** see TESTING.md, 0.4.0. Windows was locked during
most of the work; the packaged camera check, app window and test-mode watchdog
were tried after the release, once it was unlocked.

## 2026-11-29: Windows Hello check, version 0.3.0 (built with Claude Code)

**Request.** The owner accepted the offer to add a Windows Hello check before
stopping, retraining or changing settings.

**Approval:** download of one wheel,
`winrt_windows_security_credentials_ui-4!10.0.28000.2957` from PyPI (8.2 KB,
MIT). Installed into `.venv` with `--no-deps --require-hashes`
(sha256 `3a48e706...a31937b`). `pip check` clean.

**Before changing anything:** nothing was running; 0.2.0 sources saved to
`backups/v0.2.0.zip`.

**Done:** `auth.py`; gate in the app, tray and command line; two settings in a
new *Security* group; also gated pause, switch to test mode, autostart off and
clearing the log, since each weakens protection or removes its record; forced
fresh check before saving a non-matching face. Tests, then real prompts with the
owner (TESTING.md).

**Problems:** a Tk variable lifetime bug (fixed, see TESTING.md). One real prompt
had to be repeated to test Cancel.

**Left to do:** unverified items in TESTING.md; git (owner's decision).

## 2026-11-27: the app, version 0.2.0 (built with Claude Code)

**Request.** After reporting that 0.1.0 seemed to work: a GUI app to retrain,
update training, change as many settings as possible, and set up start with
Windows and all needed permissions.

**Approvals:** none new were needed: no downloads (tkinter is part of Python).
Autostart and shortcuts were **not** switched on; that is the owner's switch.

**Before changing anything:** checked that nothing was running; saved the 0.1.0
sources to `backups/v0.1.0.zip` (no git repository yet).

**Done**
1. Engine: settings schema and safe saving; new settings (head turn, detector
   score, camera-unavailable locking, loop protection switch, notifications, log
   every check, training pictures per pose); training sessions, backup, delete;
   UI-free trainer and live view; reload of settings and profile; status file and
   control; startup and permission checks; isolation variables for tests.
2. App with six pages; tray gained "Open" (also on left click).
3. Tests (TESTING.md). The tests did not read or change the owner's profile or
   `config.toml`; they ran in temporary environments, deleted afterwards.

**Bugs found and fixed**
- `is_running()` created the mutex to look for it, which could have stopped a
  starting watchdog. Found in review while adding the app's frequent polling.
- `option_add("*Font")` hid all heading fonts; the Training preview was squeezed;
  a combined camera appeared in the camera lists. Found in screenshots.
- Mouse wheel changed setting values while scrolling. Suspected in review,
  reproduced, fixed.
- A wrong test step (second window started while the first did not hold the
  one-window lock) timed out; retested properly.
- One transient camera open failure; added a single retry.

**Left to do:** the unverified items in TESTING.md; owner's decisions in ROADMAP.md.

## 2026-11-27: first version (built with Claude Code)

**Request.** A free program that checks the camera regularly and locks the laptop
if nobody, or somebody other than the owner, is at the screen. Keep everything in
this folder with enough documentation for any person or AI agent to continue.
Suggestion from the owner: use both the colour and the infrared camera.

**Approvals given by the owner:** build our own tool; download the two OpenCV Zoo
models; install nine pywinrt packages into a private environment.
**Not yet asked or approved:** autostart, git commits, any further downloads.

**Done, in order**
1. Looked at the laptop and existing products (RESEARCH.md).
2. Downloaded both models and verified SHA-256.
3. Created `.venv` (system site-packages) and installed the pywinrt packages.
4. Probed both cameras (HARDWARE.md). Found the alternating infrared frames.
5. Wrote the program, scripts, tests and tools.
6. Tested (TESTING.md).

**Bugs found and fixed by testing**
- `cv2.setLogLevel` does not exist in OpenCV 5.0.
- `win32con.IDI_SHIELD` does not exist; the tray crashed at start.

**Changes made after observations**
- Lock-loop breaker disabled in test mode, found while writing tests.
- First enrolment step now asks for the normal working posture, after seeing that
  a normal working posture can look turned to the colour camera.

**Left to do:** the owner's enrolment and the unverified list in TESTING.md.
No git repository has been created.
