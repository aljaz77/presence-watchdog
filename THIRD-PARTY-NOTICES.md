# Third-party software

Presence Watchdog itself is licensed under the GNU General Public License,
version 3 or later (see `LICENSE`).

The packaged program (installer and portable zip) also contains the following.
Their licence texts are in the `licenses` folder next to the program.

| Component | Version | Licence | Source |
|---|---|---|---|
| Python (with Tcl/Tk for the window) | 3.12 | PSF License; Tcl/Tk: BSD-style | https://www.python.org |
| OpenCV (`opencv-python`) | 5.0.0.93 | Apache-2.0 (packaging: MIT); bundled libraries listed in `LICENSE-3RD-PARTY.txt` | https://github.com/opencv/opencv-python |
| NumPy | 2.5.1 | BSD-3-Clause and others, see its `LICENSE.txt` | https://numpy.org |
| pywin32 | 312 | PSF License | https://github.com/mhammond/pywin32 |
| pywinrt (`winrt-runtime` and `winrt-Windows.*`) | 4.2.1 / 10.0.28000.2957 | MIT | https://github.com/pywinrt/pywinrt |
| PyInstaller bootloader | 6.21.0 | GPL-2.0 with an exception that allows distributing programs built with it | https://pyinstaller.org |
| YuNet face detector (`face_detection_yunet_2023mar.onnx`) | 2023mar | MIT | https://github.com/opencv/opencv_zoo |
| SFace face recogniser (`face_recognition_sface_2021dec.onnx`) | 2021dec | Apache-2.0 | https://github.com/opencv/opencv_zoo |
| NanoDet person detector (`object_detection_nanodet_2022nov.onnx`) | 2022nov | Apache-2.0 | https://github.com/opencv/opencv_zoo |

OpenCV's FFmpeg plugin (`opencv_videoio_ffmpeg`) is deliberately left out of the
package, because the program never reads video files.

The models are not stored in the git repository; `models/MODELS.md` says
where to download them and lists their SHA-256 checksums.
