# Testing

Results are from the development laptop (see HARDWARE.md). Personal measurements
of the developer's face are not published; where a number matters for the code,
only the conclusion is kept.

## Version 0.5.1 (covered camera, hidden face), 2026-12-23

**Automated:** 154 unit tests pass; new ones use made-up rooms for covered, dimmed,
nudged, swapped and partly hidden views, and check that a blocked camera locks in
every combination of the two options, and that a hidden face locks while away, not
for a passer-by, and only after a while for the owner turned away.

**Real cameras** (`tools/viewtest.py --simulate`): over several rounds with changing
brightness, 0.94 to 1.00 of the background was recognised (limit 0.2). Covers made
up in memory from the real pictures (black, bright blur, another scene) left 0.00;
hiding the middle half left about 0.45.

**Whole program**, test mode, isolated, random profile, settings that ignore every
face, empty chair allowed, one person at the desk: "would lock now (reason: person
without a visible face)" at the second check, twice in a row; the screen timeout was
held off and given back at the end.

**Not verified**
- [ ] A lens really covered (finger, tape, paper, shutter), a picture held in front
      of it, the lid tilted: run `tools/viewtest.py`
- [ ] A person with a hidden face at the empty chair; a coat on the chair; people
      walking past
- [ ] The light switched off in an empty room
- [ ] An empty room over hours, with changing daylight

## Version 0.5.0 (smart presence, empty chair option), 2026-12-23

**Automated:** 137 unit tests pass, 24 of them new: the hold, its time limit, what
ends it, keyboard and mouse use, ignoring the empty chair, stricter limits while
away, and when the screen is kept on, in the decision rules and in the loop with a
fake clock. Run once on real Windows: reading the time since the last input, and
the screen-on request (accepted; Windows reported the flags as set).

**Person detection, real cameras** (`tools/persontest.py --rounds 6`), one person
facing the screen: found in all 24 colour and all 24 infrared pictures, lowest
score 0.82 and 0.73 (limit 0.5), about 20 ms per picture.

**Packaged build:** from the build folder, isolated, random throwaway profile:
`doctor` passed with all three models, and `check --count 2`, with settings that
ignore every face, reported "a person without a visible face" both times (3.0 s per
check). Installer about 80 MB, portable zip about 102 MB.

**Not verified for 0.5.0**
- [ ] Person detection turned fully away, and on the empty chair (also with a coat
      on it): run `tools/persontest.py`
- [ ] The 0.5.0 installer run (built, not installed) and the packaged app by hand
- [ ] Both options with real cameras: turned away with and without typing, walking
      away, and a second person sitting down within the hold time
- [ ] The screen really staying on past its timeout, on mains and on battery
- [ ] How often coming back to the empty chair locks the owner out
- [ ] The four new settings seen on screen

## Version 0.4.0 (defaults, colour only, packaged build), 2026-11-29

**Automated:** 113 unit tests; all pass except `test_lock_state_is_readable`,
which needs an unlocked desktop and was run while Windows was locked. New tests:
one failing camera is shown in the status and notified once; colour-only setting
shown; the home page shows one-camera trouble in amber; the first-start offer only
appears without an infrared camera; source shortcuts keep their old arguments; a
packaged build starts its own .exe. The policy tests now use fixed numbers, so
they no longer change with the defaults.

**Packaged build** (PyInstaller 6.21, onedir, isolated test folder):
- `PresenceWatchdog-cli.exe doctor`: both cameras listed, both models loaded,
  Windows Hello `AVAILABLE`; `status` printed version 0.4.0.
- Installer (Inno Setup 6.7.3, per user): silent install into a temporary folder,
  Start menu shortcut and uninstall entry created, `doctor` ran from there;
  silent uninstall removed the folder, shortcut and entry. Existing shortcuts with
  the same name that belonged to a source copy were left alone (the uninstaller
  checks where a shortcut points).
- The real installer refused to run while a watchdog was running ("close it
  first"), as intended. The install test used a build made with `/DNoAppMutex`.
- Sizes: installer about 73 MB, portable zip about 94 MB, installed 186 MB.
- After the release, with Windows unlocked, isolated folder, throwaway random
  profile: `PresenceWatchdog-cli.exe check --count 2` captured from both cameras
  (3.0 to 3.1 s per check); `PresenceWatchdog.exe` with no arguments opened the
  app window; `PresenceWatchdog.exe run --dry-run` ran in test mode with the new
  defaults, wrote the status file and log, and stopped on
  `PresenceWatchdog-cli.exe stop`.
- The published release files were downloaded back; `SHA256SUMS.txt` matched.

**Not verified for 0.4.0**
- [ ] The packaged app used by hand: Training, Live view, Settings, Startup page
- [ ] The packaged watchdog's tray icon and menu, and the app starting it
- [ ] Start with Windows from the installed app, then a reboot
- [ ] The installer's normal (not silent) wizard, desktop icon, "launch now",
      and the uninstall question about deleting data
- [ ] The portable zip run from another folder (data next to the .exe)
- [ ] A PC without an infrared camera, including the first-start offer
- [ ] Colour only (infrared switched off) on real cameras
- [ ] SmartScreen on another PC (the files are not code-signed)

## Version 0.3.0 (Windows Hello check), 2026-11-29

**Automated:** 107 unit tests pass. `tests/test_auth.py` covers the gate's rules,
and runs `tests/gate_scenarios.py` (19 scenarios) in a separate isolated process
with a fake Hello: for each protected action in the app, cancelling changes
nothing and approving does it; resume, turning autostart on and everything in
test mode do not ask; the window cannot be navigated or closed during a prompt;
the tray menu logic and the `stop` and `enroll` commands are guarded.

**Real Windows Hello**, from `pythonw.exe`, answered by the developer: approving
returned `VERIFIED` (prompt seen with focus, also while the infrared camera was
held open and kept delivering frames); cancelling returned `CANCELED` and the
action was refused with the right message.

**Found and fixed:** each app prompt created a short-lived Tk variable that Python
later freed on a worker thread ("main thread is not in main loop" messages in
the scenario run; none after the fix).

**Not verified for 0.3.0**
- [ ] A real prompt started by clicking a button in the app (script only)
- [ ] A real prompt from the tray menu of a really protecting watchdog
- [ ] `stop.bat` and `enroll.bat` with a real prompt
- [ ] Behaviour when Hello is unavailable or locked out, on real Windows
- [ ] The *Security* settings group seen on screen (seen in a screenshot by the
      developer, not checked further)

## Version 0.2.0 (the app), 2026-11-27

**Automated:** 95 unit tests pass. New ones cover the settings schema, safe
saving, old config and old (0.1.0 format) profile loading, training sessions,
backup and delete, the "same person?" guard, reload, status headlines, settings
applied to a running loop, autostart and shortcuts (in a temporary folder),
permission checks (with a fake registry) and the camera open retry.

**The app with real cameras**, in an isolated temporary environment, driven by a
script with dialogs auto-answered. Only test mode was started.

| Checked | Result |
|---|---|
| Train from scratch | 35 s, 30 + 30 samples, consistent samples on both cameras |
| Add quick training | second session with 10 + 10 samples |
| Cancel during training | profile unchanged |
| Profile of "somebody else" (random numbers), answer No | warning shown, default No, unchanged |
| Live view | 33 updates, all `owner`; cameras released on leaving the page |
| Camera test | a face on both cameras |
| Start test mode from Home | running, status and last check shown |
| Pause, resume | headline followed |
| Save settings while running | watchdog logged "New settings applied" |
| Train while running | paused during training, resumed, profile reloaded |
| Second app window (`pythonw`) | refused, exit code 0, one window |
| Delete face data while running | watchdog stopped, both files gone, start disabled |
| Mouse wheel over settings | before the fix five values changed; after it none |
| Page layout | screenshots of pages without camera pictures, made-up data |

After the engine changes: `selftest.py --rounds 8` recognised the person in front
8 times out of 8 and called a random profile `stranger` 5 times out of 5;
`soaktest.py --checks 100` had no camera errors, memory about 244 MB, handles
flat, 2.83 CPU s per check, about 2.2% CPU on 16 threads. (The first self-test
run after the changes hit the transient camera error in HARDWARE.md; the retry
was added afterwards, and is covered by unit tests with a fake camera.)

**Not verified for the app**
- [ ] Used by hand with a mouse (everything above was driven by script)
- [ ] The tray's left click opening the app, and the new tray menu
- [ ] Start with Windows switched on from the app, then a reboot
- [ ] The "Open Settings" buttons
- [ ] Other display scalings
- [ ] `enroll.bat` since it was moved onto `trainer.py`
- [ ] A failing or missing camera as shown by the app

## Version 0.1.0, 2026-11-27

**Automated:** 54 unit tests pass (`python -m unittest discover -s tests`):
decision rules, lock loop with fake clock and fake lock, settings validation,
profile encryption round trip, infrared frame filtering, reading the lock state
while unlocked.

**Live self-test** (`tools/selftest.py --rounds 40`; one person, one lighting
condition, temporary profile made seconds earlier): the person in front was
`owner` 40/40; a random profile was `stranger` 5/5, with similarities far below
any threshold. Infrared similarities for the real person were higher and
steadier than colour ones.

These are optimistic: same session, same light. And a **random profile is not a
second person**. It exercises the code path but says nothing about how similar a
real stranger would score.

**Soak** (`tools/soaktest.py --checks 150`): no camera errors; memory settled
around 250 to 256 MB; handles constant after the first check; 2.70 CPU seconds
and 3.33 s wall time per check; estimated 2.0% average CPU on 16 threads.
Verdicts with the random profile were 98 `stranger`, 52 `uncertain` (see the head
angle note in HARDWARE.md).

**Enrolment capture:** the real capture loop gathered 30 + 30 samples in 20 s
(window drawing replaced by a stub, nothing saved, poses not actually performed).

**Whole program in test mode**, with a throwaway random profile, once with a
console and once with `pythonw.exe`: tray window created, grace period, checks
from the worker thread, "would lock" decision (console run), second instance
refused, `status`, `stop`, clean exit.

## NOT verified yet (all versions)

Do these before relying on it. Use test mode for all but the real-lock items.
Tick them only when the result is known.

- [ ] A normal working day in test mode: count false "would lock" messages
- [ ] Empty chair: time until "would lock"
- [ ] **A real second person** at the desk: verdict and similarity scores
- [ ] Second person beside the owner
- [ ] The owner's photo on a phone held to the camera (expect `spoof_suspected`)
- [ ] A printed photo of the owner (it may well pass)
- [ ] Dim room, dark room, bright window behind, sun on the camera
- [ ] Glasses on and off, headset, hand on face, drinking
- [ ] Looking at an external monitor for a long time
- [ ] During a Teams or Zoom video call
- [ ] Camera shutter closed (expect lock, as for an empty chair)
- [ ] Tray menu by mouse: open app, pause, resume, open log, quit
- [ ] Real lock: check the log says "Windows is locked; camera released" and that
      Windows Hello still unlocks quickly
- [ ] Sleep and wake; autostart and a reboot

The developer reports that the settings which became the 0.4.0 defaults "work
fine" on the development laptop. No numbers were recorded, so the items above
stay open.

## Tuning

`check.bat` (or `PresenceWatchdog-cli.exe check`) prints one line per check:

```
owner | color: best=0.78 owner | infrared: best=0.88 owner
```

`best` is the highest similarity seen. Compare your own scores with another
consenting person's, per camera, then set `owner_threshold` below your usual low
and `stranger_threshold` above their usual high, keeping a gap. SFace's published
cosine threshold is 0.363; it was set on colour pictures, and its fit for
infrared here is untested. The 0.4.0 defaults (0.60 / 0.50) are stricter than
that and suit the development laptop; if you are often "unclear" or locked out,
lower them a little, or train again in your usual light.

If the colour camera often says "unclear" while you or a stranger face the main
screen, compare the *head turn* number in Live view with *How far a head may
turn* (`max_head_turn`, see HARDWARE.md).

For timing, run `run --dry-run --verbose` and read the timestamps in the log.
