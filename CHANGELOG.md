# Changelog

## 0.5.0 (2026-12-23)

- New setting *Stay unlocked while I am still there* (off by default): for a
  while after you were last recognised (default 2 minutes), turning away does
  not count: an unclear face, a person without a visible face (new NanoDet model,
  3.8 MB), or keyboard and mouse use is enough. A clear stranger still locks.
- New setting *Lock when nobody is there* (on by default). Off: an empty chair
  does not lock and the screen does not time out. Somebody else still locks: once
  the chair is empty, at the first clear look, and by default also at the first
  unclear face (*Unclear face while I am away: checks to lock*). The status and
  the Home page say so.

## 0.4.0 (2026-11-29)

- Stricter defaults: check every 3 s; lock after 1 check for somebody else, 2 for
  nobody or a possible photo, 3 for an unclear face; "counts as you" 0.60,
  "someone else below" 0.50, smallest face 0.10, for both cameras. Existing
  settings files keep their values.
- PCs without an infrared camera: the app offers colour only on first start;
  clearer help and health checks
- Home page and tray say when one camera is off or not working
- Installer (per user, no admin) and portable zip, built with PyInstaller and
  Inno Setup; settings and data in `%LOCALAPPDATA%\Presence Watchdog` when
  installed
- New `doctor` command; program icon
- Licensed under GPL-3.0-or-later

## 0.3.0 (2026-11-29)

- Windows Hello check before stopping, pausing or switching to test mode, saving
  settings, changing training or face data, turning off start with Windows, and
  clearing the log; in the app, the tray menu and the `stop` / `enroll` commands
- Saving a face that does not match always asks again
- New settings: *Ask for Windows Hello* (on), *Do not ask again for* (60 s)
- Needs `winrt-Windows.Security.Credentials.UI`

## 0.2.0 (2026-11-27)

- Desktop app: Home, Face training, Live view, Settings, Startup & permissions, Log
- Training: sessions, add (quick or full), remove, undo, delete; warns when new
  samples do not look like the trained person
- All settings editable with ranges and presets; new settings for head turn,
  detector score, locking on camera failure, loop protection, pop-ups, logging
  and training size
- The running watchdog applies new settings and training without a restart
- Start with Windows, shortcuts, permission and health checks
- Tray: left click opens the app
- Fixed: checking whether the watchdog runs could disturb its start
- A failed camera open is retried once
- Old settings files and face profiles keep working

## 0.1.0 (2026-11-27)

First version.

- Owner recognition on the colour and infrared cameras
- Locks for: nobody, somebody else, unclear face, suspected photo on a screen,
  and optionally somebody beside the owner
- Tray icon with pause, resume, log and quit
- Test mode that never locks; one-off `check` command
- Guided enrolment; encrypted profile that holds no pictures
- Pauses itself after repeated locking; warns when cameras are unavailable
- Autostart scripts (not yet run)
