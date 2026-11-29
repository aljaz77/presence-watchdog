"""Hardware diagnostic: list Windows camera sources and measure what each delivers.

Prints numbers only (format, size, brightness, number of faces). It never saves
or displays an image. Run this first on any new machine:

    .venv\\Scripts\\python.exe tools\\probe_cameras.py
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import cv2
import numpy as np
from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.capture import (
    MediaCapture,
    MediaCaptureInitializationSettings,
    MediaCaptureMemoryPreference,
    MediaCaptureSharingMode,
    StreamingCaptureMode,
)
from winrt.windows.media.capture.frames import MediaFrameSourceGroup
from winrt.windows.storage.streams import Buffer

MODEL = Path(__file__).resolve().parents[1] / "models" / "face_detection_yunet_2023mar.onnx"


async def probe(group, info, seconds: float = 3.0) -> None:
    print(f"\n== {group.display_name} / {info.source_kind.name}")
    settings = MediaCaptureInitializationSettings()
    settings.source_group = group
    settings.sharing_mode = MediaCaptureSharingMode.SHARED_READ_ONLY
    settings.memory_preference = MediaCaptureMemoryPreference.CPU
    settings.streaming_capture_mode = StreamingCaptureMode.VIDEO
    capture = MediaCapture()
    started = time.monotonic()
    await capture.initialize_async(settings)
    source = capture.frame_sources[info.id]
    fmt = source.current_format
    print(f"   current format: {fmt.subtype} {fmt.video_format.width}x{fmt.video_format.height}")
    reader = await capture.create_frame_reader_async(source)
    status = await reader.start_async()
    print(f"   reader start: {status.name}")

    detector = cv2.FaceDetectorYN.create(str(MODEL), "", (320, 320), 0.7)
    first_frame_after = None
    last_time = None
    rows = []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        await asyncio.sleep(0.02)
        ref = reader.try_acquire_latest_frame()
        if ref is None or ref.video_media_frame is None:
            continue
        stamp = ref.system_relative_time
        if stamp == last_time:
            continue
        last_time = stamp
        bitmap = ref.video_media_frame.software_bitmap
        if bitmap is None:
            continue
        if first_frame_after is None:
            first_frame_after = time.monotonic() - started
            print(f"   bitmap pixel format: {bitmap.bitmap_pixel_format.name}")
        bgra = SoftwareBitmap.convert(bitmap, BitmapPixelFormat.BGRA8)
        w, h = bgra.pixel_width, bgra.pixel_height
        buffer = Buffer(w * h * 4)
        bgra.copy_to_buffer(buffer)
        image = np.frombuffer(memoryview(buffer), dtype=np.uint8).reshape(h, w, 4)
        bgr = np.ascontiguousarray(image[:, :, :3])
        detector.setInputSize((w, h))
        _, faces = detector.detect(bgr)
        widths = [] if faces is None else [int(f[2]) for f in faces]
        rows.append((float(bgr.mean()), widths))
    await reader.stop_async()
    reader.close()
    capture.close()

    if not rows:
        print("   NO FRAMES received")
        return
    means = [r[0] for r in rows]
    with_face = sum(1 for r in rows if r[1])
    print(f"   first frame after {first_frame_after:.2f}s, {len(rows)} frames in {seconds}s window")
    print(f"   brightness min/median/max: {min(means):.0f}/{np.median(means):.0f}/{max(means):.0f}")
    print(f"   first 16 brightness values: {[round(m) for m in means[:16]]}")
    print(f"   frames with a face: {with_face}/{len(rows)}; face widths (px) sample: {[r[1] for r in rows[-6:]]}")


async def main() -> None:
    groups = await MediaFrameSourceGroup.find_all_async()
    seen: set[str] = set()
    for group in groups:
        for info in group.source_infos:
            print(f"found: group={group.display_name!r} kind={info.source_kind.name}")
    for group in groups:
        for info in group.source_infos:
            kind = info.source_kind.name
            if len(group.source_infos) != 1 or kind in seen:
                continue
            seen.add(kind)
            try:
                await probe(group, info)
            except Exception as error:  # diagnostic tool: report and continue
                print(f"   FAILED: {type(error).__name__}: {error}")


if __name__ == "__main__":
    asyncio.run(main())
