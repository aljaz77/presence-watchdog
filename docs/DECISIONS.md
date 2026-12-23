# Design decisions

Newest at the bottom. Add, do not rewrite; if a decision is replaced, say so.
All entries below are from 2026-11-27.

**D1. Build our own instead of installing an existing app.** The ready-made
candidates were days to weeks old with few or no users, or heavy and needing
admin rights and the Windows password (see RESEARCH.md). A camera-watching,
screen-locking program should be small enough to read.

**D2. Python + OpenCV with YuNet and SFace.** Free, offline, CPU only, small
models, and OpenCV was already installed.

**D3. Both cameras through WinRT MediaCapture** (pywinrt; installation approved
by the owner). The owner asked for colour plus infrared. Infrared helps in dim
light, gives a second recognition opinion, and can expose a face shown on a
screen.

**D4. Shared read-only, open per check.** Never take cameras from other
programs, and leave them free for Windows Hello. Cost: about 3 s per check and
a camera light that blinks.

**D5. Fusion favours recognising the owner.** Either camera may confirm the
owner, with one exception: when infrared works but shows no face at all, a
colour-only match is treated as suspicious. Switch:
`require_ir_confirmation`.

**D6. Turned faces are never "stranger".** Recognition is unreliable off-axis, so
they are `uncertain`, which still locks, only later.

**D7. Score instead of separate counters**, so mixed suspicious results add up.

**D8. Broken camera: warn, do not lock.** Locking on camera errors would lock the
owner out whenever a driver misbehaves. The tray and a pop-up say that there is
no protection. This is a deliberate fail-open choice.

**D9. Test mode (`--dry-run`)** so behaviour can be judged before it can lock.

**D10. Lock only, never unlock.** Windows Hello and the PIN already unlock.
Handling the password would add much risk for little gain.

**D11. Store embeddings only, DPAPI-encrypted, in `data/`** inside the project,
so everything is in one folder and git ignores it.

**D12. Tray icon with pywin32**, which was already present. No extra package.

**D13. Virtual environment with system site-packages.** Reuses the installed
OpenCV, NumPy and pywin32; only the `winrt-*` packages were added, privately.

**D14. "Somebody beside the owner" does not lock by default.** The request was
about someone else being at the screen instead of the owner. Colleagues looking
over a shoulder would otherwise lock constantly. Switch:
`lock_when_others_present`.

**D15. The app uses tkinter.** It ships with Python, so no download and no new
dependency. Trade-off: plainer look than a web or Qt interface.

**D16. App and watchdog are separate processes.** Protection must not depend on
a window being open or on the app being free of bugs. Control uses plain Windows
means (process, named event, window message, two files). Any program of the same
user could use them too, which adds little to what such a program can already do
(end the process).

**D17. The watchdog reloads settings and profile when the files change.** A bad
settings file keeps the old settings and says so. A deleted profile is dropped
from memory and the watchdog reports that it is not protecting.

**D18. One schema describes all settings** (`settings_schema.py`) for validation,
the file writer and the app. The app rewrites `config.toml` with generated
comments, so hand-written comments are lost; one backup is kept.

**D19. Training is grouped in sessions, with one-step undo.** A bad added session
can be removed. Adding or replacing is guarded by a "same person?" comparison.
It is a guard against mistakes, not against someone who controls the unlocked
laptop.

**D20. No password or Windows Hello gate on the app (yet).** Anyone at the
unlocked laptop can end the process anyway. A Hello prompt before stop, settings
and training would still raise the bar; it needs one more pywinrt package, so it
waits for the owner's decision (ROADMAP).

**D21. The app never grants permissions.** It reads the state and opens the right
Settings page.

**D22. Retry a failed camera open once.** One transient failure was seen; two
failures in a row are reported as unavailable.

**D23. Windows Hello before actions that weaken protection** (replaces D20; asked
for by the owner, who also approved the one extra package). On by default. In the
tray and command line too, or the app's check would be pointless.

**D24. When Hello cannot answer.** Errors and refusals deny. "Not available / not
set up / disabled by policy" allows, and says so: otherwise the owner could be
unable to stop a program that locks their laptop, and changing Hello's setup
already requires their credentials. Escape hatch for a broken Hello: edit
`config.toml`.

**D25. Not a security boundary, on purpose.** The settings file, face data, stop
event and process stay reachable for any program of the same user. Signing or
protecting them would not stop someone who can end the process, and would add
complexity. Documented in the README instead.

**D26. A successful check is remembered for 60 s**, per process, to avoid asking
several times in a row. Saving a face that does not match always asks again,
because the person in front of the camera may have changed since the check.

**D27. Stricter defaults from the owner's tuning (0.4.0).** Check every 3 s,
recheck after 1 s; lock after nobody x2, stranger x1, unclear x3, possible photo
x2; per camera "counts as you" 0.60, "someone else below" 0.50, smallest face
0.10 of the picture; infrared uses the same limits as colour. These are the
settings the owner used and reported as working well. They lock faster but ask
more of recognition: a weak profile or poor light gives more "unclear". The
timing and lock counts equal the *Strict* preset; *Balanced* still gives the old
timing. Old settings files keep their own values.

**D28. Colour only is the existing camera switch, not a new mode.** Switching
*Use this camera* off for infrared already worked. Added: a first-start offer when
no infrared camera is listed (only before any settings or profile exist, so it
needs no Windows Hello check), clearer help and health-check texts, and an honest
status that says when one camera is off or failing. A camera that is on but
missing is never turned off automatically: on a PC that has one, a broken
infrared camera must show up as a problem, not as a quiet downgrade.

**D29. Packaged with PyInstaller (onedir) and Inno Setup, per user.** Onedir
starts fast and leaves no files in a temp folder. Two .exe files share the
libraries: a window-less one (app and watchdog, so no console flashes) and a
console one for commands. The installer needs no administrator rights and
installs under `%LOCALAPPDATA%\Programs`; settings and face data go to
`%LOCALAPPDATA%\Presence Watchdog`, so updates and uninstalls keep them unless
the owner chooses otherwise (the uninstall question defaults to keep). Start
with Windows is not offered by the installer: it belongs in the app, after
training. The uninstaller removes only shortcuts that point into its own folder.
OpenCV's FFmpeg plugin is left out (30 MB, LGPL, unused). The files are not
code-signed (no certificate).

**D30. Licence GPL-3.0-or-later** (owner's choice). Compatible with the bundled
MIT, Apache-2.0, BSD and PSF components; their notices ship in `licenses\`.

**D31. Public repository without private data.** `data/`, `config.toml`,
`.venv/`, `backups/`, build output and the model files are git-ignored. The docs
were trimmed of personal measurements and details of the development laptop
before publishing (owner's choice). Commits use the owner's GitHub no-reply
address.

**D32. "Stay unlocked while I am still there" is time-limited and off by default**
(2026-12-23, asked for by the owner). After the owner is recognised, unclear faces
are forgiven, and unclear or empty pictures too while there was keyboard or mouse
input in the last 10 s, for at most `smart_hold_s` since the last recognition. A
stranger or possible photo ends it. Only the time since the last input is read,
never keys. Cost: somebody who sits down after the owner left and keeps their face
unclear is tolerated until the time is up. A person turned fully away, not typing,
still looks like an empty chair, because only faces are detected.

(The last sentence was solved the same day, see D35.)

**D33. The empty chair can be ignored** (`lock_on_empty_chair = false`,
2026-12-23, asked for by the owner). Such a check neither adds to nor clears the
score, so a stranger cannot erase evidence by ducking away. The status text says
that an empty chair does not lock (rule 4). A covered lens looks like an empty
chair and then does not lock either.

**D34. With the empty chair ignored, keep the screen on and trust less**
(2026-12-23, asked for by the owner: this mode is for when the screen must stay
on). `SetThreadExecutionState` from the watch thread, so Windows drops it if the
program dies. Released while paused, locked, remote, or after 6 checks without a
camera: then Windows' own timeout is the last protection. After `checks_nobody`
empty checks in a row the chair counts as "away": forgiveness (D32) ends, checks
come at the recheck interval, a stranger or possible photo locks at once and an
unclear face after `checks_unclear_when_away` (1). The smallest face size was not
lowered, because distant faces are poorly recognised and the owner walking about
the room would cause locks.

**D35. NanoDet tells "turned away" from "empty chair"** (2026-12-23; the owner
approved the download). Chosen over YOLOX-S (ten times the size) and MediaPipe's
detector (no accuracy listed). It runs only with `smart_presence` on and no face in
either camera, and can only do one thing: extend the hold of D32 within its time
limit. It never locks and never identifies. If the model is missing or fails, the
answer is "nobody", which is stricter, with one log line and a failed health check.
A person must be at least 0.2 of the picture wide, score 0.5, in two pictures.

**D36. A camera that cannot see the room is suspicious, not an empty chair**
(2026-12-23; the owner found that covering the camera got around D33, and suggested
both parts; replaces the last sentence of D33). `view.py` calls a view blind when
hardly any part has detail, and changed when under a fifth of the known background
is left. Only if every working camera is blind or changed, and there is no face,
is the verdict `camera_blocked`. It counts in every mode and ends the hold of D32,
or covering the lens and typing would keep the PC open. A darkened room is told
apart when at least half of the background is still faintly recognisable.
The background is a 160x90 detail picture in memory, follows slow changes, leaves
out the area around faces, and is forgotten at every grace period. A view with a
face in it is always accepted, so moving the laptop while sitting at it is fine.
With the empty chair allowed, cameras that fail also lock, after the same number of
checks: there, D8's "warn only" would be a way in. Otherwise D8 stands.

**D37. With the empty chair allowed, a hidden face locks** (2026-12-23, owner's
choice, knowing that a coat or a passer-by may lock; replaces "it never locks" in
D35). Needs `checks_person_when_away` (2) checks, so one glimpse is not enough, and
three quiet checks clear it. While the owner was recognised within `smart_hold_s`
and the chair was not empty since, it is taken for the owner turned away; after that
it counts, or a quick swap would never be noticed. Here a broken model is the laxer
case, so the status says when person detection does not work.
