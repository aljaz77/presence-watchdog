# Presence Watchdog

Locks your Windows PC when you are not in front of it, or when somebody else is.
It looks through the camera every few seconds: the colour camera, and, if the PC
has one, the infrared camera that Windows Hello uses. Everything runs on your PC.
No pictures are saved and nothing is uploaded.

**Version 0.5.1.** Free software under the GPL-3.0. Real-world testing is not
finished: see the open list in [docs/TESTING.md](docs/TESTING.md).

## Install

Download from [Releases](https://github.com/aljaz77/presence-watchdog/releases):

- **`PresenceWatchdog-<version>-setup.exe`**: installs for your Windows account
  only. No administrator rights. Adds a Start menu entry.
- **`PresenceWatchdog-<version>-portable.zip`**: unzip anywhere and run
  `PresenceWatchdog.exe`. Settings and face data stay in that folder.

Needs Windows 10 or 11 (64-bit) and a camera. `SHA256SUMS.txt` lists the
checksums. The files are not code-signed, so Windows SmartScreen may warn the
first time: *More info*, then *Run anyway*.

To run from source instead, see [For developers](#for-developers-and-ai-agents).

## The app

Open **Presence Watchdog** from the Start menu (or run `PresenceWatchdog.exe`).
While the watchdog runs, a left click on the shield icon next to the clock also
opens it. Closing the window does **not** stop protection.

| Page | What you do there |
|---|---|
| **Home** | See whether you are protected. Start protection, start test mode, stop, pause, resume. See the last decision. |
| **Face training** | Train from scratch, add training, name and remove sessions, undo the last change, delete your face data. |
| **Live view** | See the cameras with a coloured box, similarity score and head turn per face. Never locks. |
| **Settings** | Every setting, with an explanation and its allowed range. Three presets. Tick *Show advanced settings* for the rest. |
| **Startup & permissions** | Start with Windows, shortcuts, permission and health checks, camera test. |
| **Log** | What happened, optionally only locks, warnings, starts and stops. |

## First-time use

1. *Startup & permissions*: check that every line has a green tick.
2. *Face training*: **Train from scratch**. Sit where you normally work, alone in view.
3. *Home*: **Start test mode**. It never locks; a pop-up and the log say when it
   would have. Use it until you trust it.
4. *Home*: **Start protection**.
5. Optional: *Startup & permissions*, **Start protection when I sign in**.

Unlock as you always do, with Windows Hello or your PIN. This program never asks
for, sees or stores your PIN or password.

## PCs without an infrared camera

On first start, if the PC has a colour camera but no infrared one, the app offers
to use the colour camera only. You can also switch *Use this camera* off under
*Infrared camera* in Settings. Without infrared, a photo of you on a phone or
screen is not recognised as a photo, so protection is weaker. The Home page and
the tray say "with the colour camera only". (Not yet tried on such a PC.)

If a camera that is switched on stops working, checks continue with the other
one, and the Home page and tray say which camera is not working.

## Windows Hello check

Before anything that weakens protection, Windows Hello asks you to confirm it is
you (face, fingerprint or PIN, in Windows' own prompt):

| Asks | Does not ask |
|---|---|
| Stop, pause, or switch to test mode while really protecting (app, tray menu, `stop` command) | Start, resume |
| Save settings | Look at any page, Live view, camera test |
| Train, add training, remove or restore a session, delete face data (and `enroll`) | Anything about stopping or pausing **test mode** |
| Turn off *Start with Windows* | Turn it on; shortcuts |
| Clear the log | |

- After a successful check it does not ask again for 60 seconds (*Do not ask
  again for*, advanced; 0 asks every time). The app and the tray each remember
  their own.
- If new training does not look like you and you choose to save it anyway, it
  **always** asks again.
- Face recognition can approve **by itself**, without a click, whenever Windows
  Hello can see you. If somebody else presses Stop while you are within view of
  the camera, Hello may approve it.
- If Windows Hello is not set up or not available, the action is allowed and you
  are told that nobody was checked.
- Switch it off with *Ask for Windows Hello* in Settings (this asks one last
  time). **If Windows Hello is broken**, put `require_windows_hello = false`
  under `[app]` in `config.toml` (see [Where things are](#where-things-are)).

## When it locks

With default settings (a check every 3 seconds, about 3 seconds per check):

| What the cameras see | Locks after | Roughly (estimated, not timed) |
|---|---|---|
| Somebody else, not you | 1 check | 3 to 7 s |
| Nobody | 2 checks | 8 to 12 s |
| "You" in colour, but no face in infrared (photo on a screen?) | 2 checks | 8 to 12 s |
| A face that cannot be judged (turned away, bad light) | 3 checks | 12 to 16 s |
| You, with somebody beside you | never (can be switched on) | |

Two settings change this:

- **Stay unlocked while I am still there** (off by default): for up to 2 minutes
  after you were last recognised, turning away does not count. An unclear face, a
  person seen without a face, or keyboard and mouse use is enough. It cannot tell
  *who* a person without a visible face is, so somebody who takes your place and
  keeps their face hidden also gets this time, and something that looks like a
  person (a coat on the chair, for example) could delay locking as long.
- **Lock when nobody is there** (on by default): turn it off when you need the
  screen to stay on. An empty chair then does not lock, and
  the display and sleep timeouts are held off while the watchdog is really
  watching (not while paused, locked, or with failed cameras). Once the chair is
  empty it checks more often, and the first look at somebody else locks, even an
  unclear face. That can also lock as you come back; if so, raise *Unclear face
  while I am away*. A person close by whose face cannot be seen locks after 2
  checks; if a coat on the chair or people walking past do that, raise *Hidden face
  while I am away*. If you turn fully away yourself, that is tolerated for up to 2
  minutes after you were last recognised. Faces smaller than *Smallest face that counts* are still
  ignored, so somebody reading the screen from further away is not noticed. A
  screen saver, closing the lid, or a company lock policy is not held off.

**Covered or moved camera:** if there is no face and no camera sees the usual
background any more (a covered lens, something held in front of it, the lid tilted
away), it locks after 2 checks, whatever the two settings above say. One camera
that still sees the room is enough to carry on. With *Lock when nobody is there*
off, cameras that stop working (a shutter that switches them off, for example)
lock too. Switching off the light in the room can look like a covered lens.

One clear sighting of you resets the count. It does not check while Windows is
locked, during Remote Desktop, while paused, or for 20 s after start, unlock or
wake-up. Before 0.4.0 the defaults were more relaxed; the *Balanced* preset
gives those timings back.

## Training tips

- **Add training** when something changes: glasses, another seat or monitor,
  evening light. *Quick* takes about 15 seconds, *full* about 40.
- If new samples do not look like the person already trained, the app warns you
  and the safe answer is preselected. Answer **No** if it was somebody else.
- **Undo last change** goes back one step. Press it again to return.
- The running watchdog is paused while you train and picks up the result by
  itself. If the app crashed during training, that pause ends within 10 minutes.

## Tuning

Open *Live view* and watch the numbers while you work, turn your head, or have a
consenting colleague sit down.

| Problem | Try, in this order |
|---|---|
| Does not recognise you | add training in that situation; only then lower *Counts as you from* (default 0.60) |
| Says "unclear" when you face your main screen | raise *How far a head may turn* (advanced) until it is just above your *head turn* number |
| Locks when you turn away | *Stay unlocked while I am still there* |
| Locks too eagerly | the *Balanced* or *Relaxed* preset, or more checks for *Nobody there* or *Unclear face* |
| "Possible photo" in bright sunlight | turn off *Infrared must also see a face* (weakens protection) |
| Camera light blinks too often | longer *Time between checks* |

Press **Save**. A running watchdog applies changes by itself, no restart needed.

## Permissions

No administrator rights are needed. The app cannot give itself camera or
notification access: Windows only lets you do that. *Startup & permissions*
shows the state and opens the right Settings page. For the camera, *Camera
access*, *Let apps access your camera* and *Let desktop apps access your camera*
must be on.

**Start with Windows** adds one shortcut to your own Startup folder. If you
disable it in Task Manager, the app tells you.

## What it cannot do

This is a convenience layer, **not a security guarantee**. Keep using `Win+L`
when it matters.

- A **printed photo** of you may fool it. The infrared check is aimed at photos
  on phones and monitors, and has not been tried with a real phone yet.
- It has not yet been tested against **a real second person**.
- **The Windows Hello check is a speed bump, not a wall.** Someone at your
  unlocked PC can still end the program in Task Manager, edit `config.toml`
  (which can switch the check off, and a running watchdog applies it), delete
  files, or remove the startup shortcut.
- If the cameras stop working, by default it **does not lock**. It warns you.
  (You can change that in advanced settings.) A covered lens is different:
  that locks.
- The camera light comes on briefly at every check.

## Privacy

- Camera pictures exist only in memory.
- Your face profile is a set of numbers, encrypted for your Windows account, in
  `owner_profile.bin`. The previous version is kept beside it for *undo*.
  **Delete my face data** erases both.
- The logs hold times, decisions, scores and app actions.
- The program makes no network connections.
- It watches whoever is in front of the camera, including other people. If this
  is a work computer or others sit at your desk, check what your company's rules
  require.

## Where things are

| Installed with the setup | Portable zip | From source |
|---|---|---|
| Program: `%LOCALAPPDATA%\Programs\Presence Watchdog` | the unzipped folder | this folder |
| Settings: `%LOCALAPPDATA%\Presence Watchdog\config.toml` | `config.toml` next to the .exe | `config.toml` here |
| Face profile, logs: `%LOCALAPPDATA%\Presence Watchdog\data` | `data\` next to the .exe | `data\` here |

`PresenceWatchdog-cli.exe` (next to the app) runs commands in a console:
`status`, `doctor` (health checks), `check --count 5` (prints decisions, never
locks), `stop`, `enroll`, `run --dry-run`.

**Uninstall** from Windows Settings, *Apps*. Stop protection first (the
uninstaller asks you to). It asks whether to delete your face profile and
settings too; the safe default keeps them. **Updating:** run the new setup; your
training and settings stay.

## For developers and AI agents

Start with [AGENTS.md](AGENTS.md). Short version, in PowerShell, with Python 3.12:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

`setup.ps1` creates `.venv`; the three models must be downloaded into
`models\` as described in [models/MODELS.md](models/MODELS.md). Then open the
app with `Open Presence Watchdog.bat`, or use the scripts in `scripts\`.
`packaging\build.ps1` builds the installer and the portable zip.

## Licence

GPL-3.0-or-later, see [LICENSE](LICENSE). Bundled components and their licences:
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
