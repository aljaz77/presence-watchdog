# Architecture

## Two processes

```
 app (gui)                                    watchdog (run)
 starts it ......... subprocess ............> tray (main thread) + service (worker)
 stop .............. named event ...........> service loop ends
 pause / resume .... window message ........> tray -> PauseControl
 shows state <...... data/status.json ....... StatusWriter
 saves settings .... config.toml ...........> reload.Watched -> Service.apply_config
 saves training .... data/owner_profile.bin > reload.Watched
```

The app is optional: the watchdog runs without it, and closing it changes
nothing, except that an unfinished training is cancelled and its pause lifted.

## Flow of one check

```
cameras.grab_burst(color) ─┐                     ┌─ policy.summarize ─> CameraReport ─┐
                           ├─> faces.observe ────┤                                    ├─> policy.fuse ─> Verdict
cameras.grab_burst(IR)  ───┘   (detect + embed   └─ policy.summarize ─> CameraReport ─┘                    │
   (both at once)               + compare)                                                                 v
                                                                      service.step <── policy.LockPolicy.update
                                                                           │
                                                                           └─> winsys.lock_workstation
```

## Modules (`src/presence_watchdog/`)

| Module | Job |
|---|---|
| `__main__.py` | command line, logging, wiring |
| `config.py` | settings dataclasses, strict TOML loading, validation |
| `policy.py` | all decisions (pure Python) |
| `cameras.py` | WinRT MediaCapture, frame conversion, lit infrared frames |
| `faces.py` | YuNet detection, SFace embedding, template matching |
| `persons.py` | NanoDet: is a person there, face or not |
| `view.py` | covered lens and changed background |
| `checker.py` | one check: both cameras to one `CheckResult` |
| `service.py` | the loop: grace, pause, locked, remote, sleep, lock-loop breaker |
| `tray.py` | notification-area icon and menu |
| `trainer.py` | sample capture without UI, quality and "same person?" checks |
| `enroll.py` | command-line enrolment with an OpenCV window |
| `profile.py` | encrypted owner profile: sessions, backup, restore, delete |
| `settings_schema.py` | label, help, range and group of every setting; presets |
| `reload.py` | reload a file when it changes |
| `control.py` | app-to-watchdog control and the status file |
| `liveview.py` | continuous annotated camera view without UI |
| `startup.py` | autostart and app shortcuts |
| `diagnostics.py` | permission and health checks (read-only) |
| `gui/app.py` | window, navigation, background jobs, one camera job at a time |
| `gui/common.py` | shared widgets and texts |
| `gui/home.py`, `training.py`, `live.py`, `settings.py`, `setup_page.py`, `logpage.py` | one page each |
| `winsys.py` | lock, lock state, remote session, single instance, stop event |
| `auth.py` | Windows Hello prompt and the `Gate` that decides if an action may go ahead |
| `paths.py` | all file locations, for source, installed and portable layouts |

## Decisions in detail

**Per face** (`faces.match`): cosine similarity, mean of the 3 closest stored
samples of the same camera type. Colour is only compared with colour samples,
infrared only with infrared samples.

**Per camera** (`policy.summarize`), over up to 4 frames:
- faces narrower than `min_face_width` of the picture are ignored;
- `owner`: any frame has a face at or above `owner_threshold`;
- `stranger`: at least 2 frames have a face that is **frontal** and below
  `stranger_threshold` (in a frame with the owner, the best match is set aside
  and the others are judged);
- `any_face`: a relevant face at all.

**Both cameras** (`policy.fuse`), first match wins:
1. neither delivers frames: `unavailable`
2. either sees the owner:
   - IR confirmation on, IR working, no face in IR: `spoof_suspected`
   - either sees owner and stranger together: `owner_with_others`
   - else `owner`
3. either sees a stranger: `stranger`
4. either sees any face: `uncertain`
5. else `nobody`, which `checker.py` turns into `camera_blocked` if no camera sees
   the usual room (`view.py`)

**Over time** (`policy.LockPolicy`): a suspicious verdict adds `1/N` to a score,
`N` being the checks needed for that verdict. Score 1 locks. `owner` resets it.
`unavailable` leaves it unchanged. `owner_with_others` counts only if enabled.
`nobody` leaves it unchanged when `lock_on_empty_chair` is off; `checks_nobody` of
them in a row then mean "away", with stricter limits until the owner is seen, also
for a person without a visible face (`checks_person_when_away`). The
service holds off the screen timeout in that mode. With
`smart_presence`, `uncertain` (and `nobody` during keyboard or mouse use, or when
`persons.py` sees a person) resets it
for up to `smart_hold_s` after the owner was last recognised; the log says "held".
Separately, if `lock_when_camera_unavailable_after` is above 0, that many
unavailable checks in a row lock.

**Loop states** (`service.Service.step`): Windows locked, remote session and
paused mean no checks. Leaving any of them, starting, waking from sleep and
having just locked all begin a grace period. The blocked state is read again
after each check, so pausing during a check prevents the lock.

**Lock-loop breaker:** 3 real locks within 5 minutes pause checks for 10 minutes.
Reaching a third lock requires unlocking Windows twice, so it protects an owner
whom recognition is failing. It is off in test mode.

## App threads

Tk runs on the main thread. Slow work runs on daemon threads started by
`App.background`; results return through a queue (`App.post`) drained every
30 ms. `App.start_camera_job` allows one camera task at a time, each with a
cancel event. Preview frames are dropped while the previous one is undrawn.

## Windows Hello gate

`auth.Gate.check(action)` returns allowed or not. `VERIFIED` allows and is
remembered; cancel, too many tries, busy, unknown answers and errors refuse;
"no device", "not set up" and "disabled by policy" allow with a warning.

| Caller | How it waits |
|---|---|
| app | `App.authorize`: check on a thread, window keeps redrawing; navigation and close are ignored meanwhile |
| tray (watchdog process) | `TrayIcon._guarded`: check on a thread, then posts `WM_PAUSE` or `WM_CLOSE` back; one prompt at a time; off in test mode |
| command line | blocks |

The gate is at the buttons, not at the receiving end: the stop event and the
pause message are not authenticated (see DECISIONS D25).

## Watchdog threads

The main thread runs the tray's Windows message loop. One worker thread runs the
service and calls `asyncio.run` once per check. `PauseControl` is the shared
object and is locked. `TrayIcon.set_status/notify/close` are safe to call from
the worker. A named event stops the program; a named mutex prevents two copies.

## One camera, or one camera failing

A camera switched off in Settings is skipped. A camera that is on but fails (or
has no trained samples) is listed in `CheckResult.errors` and reported
unavailable; `policy.fuse` then decides with the other camera. The service shows
this in the status ("Watching with one camera: infrared camera not working",
amber on Home) and notifies once after 6 such checks. Colour only by setting
shows "Watching with the colour camera only". On a fresh start with no settings
and no profile, the app offers colour only if no infrared camera is listed.

## Packaged build (`packaging/`)

PyInstaller "onedir" build with two programs sharing one `_internal` folder:
`PresenceWatchdog.exe` (no console; no arguments opens the app, `run` is the
watchdog) and `PresenceWatchdog-cli.exe` (console, all commands). Models and
the icon are bundled in `_internal`. `control.launcher()` returns the command
that starts this program without a console, from source or packaged; process
starts and shortcuts use it. `paths.py` picks the folders:

| Layout | Program | Settings and data |
|---|---|---|
| source | project folder | project folder |
| installed | `%LOCALAPPDATA%\Programs\Presence Watchdog` | `%LOCALAPPDATA%\Presence Watchdog` |
| portable (`portable.txt` next to the .exe) | any folder | that folder |

`packaging/build.ps1` runs the tests, builds with PyInstaller, adds licence
files, zips the portable copy and runs Inno Setup (`packaging/installer.iss`,
per user, no admin). Outputs go to `dist/`.

## Files at run time

Paths below are relative to the settings and data folder of the layout above.

| Path | Content | Private |
|---|---|---|
| `config.toml` | settings | no |
| `data/owner_profile.bin` | embeddings, DPAPI-encrypted `.npz` (`color`, `infrared` as (n,128) float32, `created`) | yes |
| `data/owner_profile.backup.bin` | the previous profile, same format | yes |
| `data/status.json` | pid, mode, status text, pause end, last check | yes |
| `data/logs/watchdog.log` | rotating, 4 x 1 MB at most | yes |
| `data/logs/app.log` | app actions and errors | yes |
| `config.toml.bak` | settings before the last save | no |

Profile `.npz` fields since 0.2.0 also include `color_session`,
`infrared_session` (int per sample) and `sessions` (JSON
`[[id, created, label], ...]`). A 0.1.0 file loads as one session.
