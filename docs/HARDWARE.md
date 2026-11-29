# Hardware and platform notes

Measured with `tools/probe_cameras.py` on the development laptop: a Windows 11
Pro (build 26200) business laptop with a built-in colour camera and a Windows
Hello infrared camera. Other laptops will differ; run the probe on yours.

## Camera sources listed by `MediaFrameSourceGroup`

| Group | Sources |
|---|---|
| the colour camera | Color |
| the infrared camera | Infrared |
| a combined group (on that laptop named `SpitCameraGroup`) | Color + Infrared (not used; single-source groups are preferred) |

| | Colour | Infrared |
|---|---|---|
| Format | NV12 1280x720 | L8 640x360 (arrives as GRAY8) |
| First frame after opening | about 0.3 s | about 0.4 s |
| Frame behaviour | brightness took about 0.5 s to settle | alternates dark (mean about 9) and lit (about 225) |
| Face found at the desk | every frame | every lit frame, no dark frame |

Both open at the same time in `SHARED_READ_ONLY` mode from a desktop Python
process, without admin rights.

## Observation: head angle differs between the cameras

In a normal working posture (looking at the screen, not at the camera), the
colour camera can see the head as clearly turned while infrared sees it as
frontal: on the development laptop the "nose offset" was about -0.55 in colour
and -0.34 in infrared, against a limit of 0.35. So colour called the face "not
frontal" in every frame and could not say `stranger`. Since 0.2.0 the limit is the
per-camera setting `max_head_turn`, and Live view shows the value. The reason for
the difference was not established. Recognition of the same face was unaffected.

## Camera listing and a transient failure

Combined colour+infrared groups are hidden from the app's camera lists. Once, one
`MediaCapture.initialize_async` call failed with `WinError -2147024893` ("cannot
find the path specified") after many open/close cycles in several processes. No
cause was established. The next three attempts on each camera and 118 further
checks had no error. `CameraStream` now retries once.

## PCs without an infrared camera

Not tested on such a PC. With the infrared camera switched off in Settings, the
program uses the colour camera alone. The decision logic for this is covered by
unit tests; a real colour-only run is listed in TESTING.md. Without infrared, the
"Possible photo" check cannot work.

## Windows Hello prompt from this program

`UserConsentVerifier.check_availability_async` returned `AVAILABLE`. Called from
`pythonw.exe` (no console, no parent window), the prompt (window class
`Credential Dialog Xaml Host`) appeared and had the focus in the two runs where
that was recorded. One prompt was approved while another process-local stream
held the infrared camera in shared mode (54 frames received, no camera error).
Those tests used the program's own helper, which asks Windows to bring the prompt
forward.

## Packaged build

`PresenceWatchdog-cli.exe doctor` from the PyInstaller build found both cameras
(WinRT), loaded both models (OpenCV) and reported Windows Hello `AVAILABLE`, in
under a second.
