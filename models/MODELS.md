# Models

Source: [OpenCV Zoo](https://github.com/opencv/opencv_zoo), downloaded 2026-11-27 (NanoDet 2026-12-23) and
verified against the SHA-256 recorded in the repository's Git LFS pointers.

| File | Job | Size (bytes) | Licence | SHA-256 |
|---|---|---|---|---|
| `face_detection_yunet_2023mar.onnx` | find faces and 5 landmarks | 232589 | MIT | `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` |
| `face_recognition_sface_2021dec.onnx` | 128-number face embedding | 38696353 | Apache-2.0 | `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79` |
| `object_detection_nanodet_2022nov.onnx` | find a person without a visible face | 3800954 | Apache-2.0 | `4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186` |

The `.onnx` files are excluded from git (size). To fetch them again:

`https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/<folder>/<file>`

where `<folder>` is `face_detection_yunet`, `face_recognition_sface` or
`object_detection_nanodet`.
`scripts\setup.ps1` checks the hashes.

A newer YuNet file (`..._2026may.onnx`) exists in the repository. It has not been
tried here. If you switch models, existing face profiles must be re-enrolled when
the **recognition** model changes.
