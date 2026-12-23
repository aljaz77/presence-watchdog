# Roadmap

## Next
1. Work through "NOT verified yet" in TESTING.md, starting with the 0.5.1, 0.5.0 and 0.4.0 lists
   (packaged app with real cameras, installer wizard, a PC without infrared).
2. Set thresholds from real scores, including a second person (use Live view).
3. Code-sign the release files, if a certificate becomes available, so
   SmartScreen does not warn.

## Ideas
- Stronger anti-spoofing. Options: compare face position between the two
  cameras; compare lit and dark infrared frames for depth cues; a liveness model
  (extra download, ask first).
- Add samples to the profile for new lighting without a full re-enrolment.
  Never learn automatically from unconfirmed faces.
- Keep the cameras open between checks if blinking or the 3 s per check bothers.
  Weigh against rule 7 in AGENTS.md.
- Check less often while idle on battery.
- A tray icon of its own that shows the state by colour (the program icon exists
  since 0.4.0; the tray still uses the Windows shield).
- A countdown pop-up with "I am here" before locking.
- Parent the Hello prompt to the app window through
  `IUserConsentVerifierInterop`, if the prompt ever appears behind it.
- A history chart of decisions and similarity scores, to help tuning.
- Move settings and face data from a source copy into an installed copy from the
  app (today: copy `config.toml` and `data\owner_profile.bin` by hand; the profile
  is encrypted for the Windows account, so it only works for the same account).
- A GitHub Actions build, so releases do not depend on one PC.

## Known weaknesses
- With the empty chair allowed, somebody who takes the owner's place within a few
  seconds and hides their face is taken for the owner turned away, until
  `smart_hold_s` after the last recognition.
- With *Stay unlocked while I am still there*, somebody who takes the owner's
  place and keeps their face unclear is tolerated until the hold time ends.
- With `require_ir_confirmation`, strong sunlight that blinds infrared would show
  as `spoof_suspected` for the real owner (not observed, not tested).
- Colour only (no infrared camera): a photo of the owner on a phone or screen is
  not detected as a photo.
- A person holding a photo of the owner on a phone next to their own face would
  count as the owner, because infrared sees *a* face. The two cameras' faces are
  not matched to each other.
- A stranger visible together with a photo of the owner is
  `owner_with_others`, which does not lock by default.
- The Hello check guards buttons only. Task Manager, editing `config.toml`,
  deleting files, the autostart script, or another program setting the stop event
  or posting the pause message all get around it (D25).
- Windows Hello can recognise the owner standing nearby and approve a click made
  by someone else.
- Training from scratch when no profile exists has nothing to compare against.
- Many training sessions may make a false match more likely (the app warns above
  150 samples per camera; that number is a guess).
- The release files are not code-signed.
