"""Camera access through Windows MediaCapture (WinRT, via the pywinrt packages).

Why not cv2.VideoCapture: it does not normally reach the Windows Hello infrared
camera. MediaCapture exposes colour and infrared sources by kind.

Cameras are opened in SharedReadOnly mode, so we never take a camera away from
another program, and only for the duration of one check.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import numpy as np
from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.capture import (
    MediaCapture,
    MediaCaptureInitializationSettings,
    MediaCaptureMemoryPreference,
    MediaCaptureSharingMode,
    StreamingCaptureMode,
)
from winrt.windows.media.capture.frames import (
    MediaFrameReaderStartStatus,
    MediaFrameSourceGroup,
    MediaFrameSourceKind,
)
from winrt.windows.storage.streams import Buffer

COLOR = "color"
INFRARED = "infrared"
_KINDS = {COLOR: MediaFrameSourceKind.COLOR, INFRARED: MediaFrameSourceKind.INFRARED}

_OPEN_TIMEOUT_S = 8.0
_OPEN_ATTEMPTS = 2  # Windows now and then fails to open a camera once
_RETRY_PAUSE_S = 0.8
_FIRST_FRAME_TIMEOUT_S = 4.0


class CameraError(RuntimeError):
    pass


@dataclass
class Frame:
    image: np.ndarray  # BGR, uint8
    stamp: object  # driver timestamp, used to skip repeats


async def find_source(kind: str, name_contains: str = ""):
    """Return (group, source_info) for the wanted camera kind.

    Groups that contain only one source are preferred. Some laptops also list a
    combined colour+infrared group, which is not needed here.
    """
    groups = await MediaFrameSourceGroup.find_all_async()
    matches = []
    for group in groups:
        infos = list(group.source_infos)
        for info in infos:
            if info.source_kind != _KINDS[kind]:
                continue
            names = f"{group.display_name} {info.device_information.name}"
            if name_contains.lower() in names.lower():
                matches.append((len(infos), group, info))
    if not matches:
        raise CameraError(f"No {kind} camera found")
    matches.sort(key=lambda m: m[0])
    _, group, info = matches[0]
    return group, info


async def list_cameras() -> dict[str, list[str]]:
    """Display names of the cameras of each kind.

    As in find_source, combined colour+infrared groups are left out when a camera
    of that kind also exists on its own.
    """
    found: dict[str, list[tuple[int, str]]] = {COLOR: [], INFRARED: []}
    for group in await MediaFrameSourceGroup.find_all_async():
        infos = list(group.source_infos)
        for info in infos:
            for kind, wanted in _KINDS.items():
                if info.source_kind == wanted:
                    found[kind].append((len(infos), group.display_name))
    result = {}
    for kind, entries in found.items():
        fewest = min((size for size, _ in entries), default=0)
        result[kind] = sorted({name for size, name in entries if size == fewest})
    return result


class CameraStream:
    """One open camera. Use as: async with CameraStream(INFRARED) as stream."""

    def __init__(self, kind: str, name_contains: str = ""):
        self.kind = kind
        self.name_contains = name_contains
        self.name = ""
        self._capture = None
        self._reader = None
        self._last_stamp = None

    async def __aenter__(self) -> "CameraStream":
        for attempt in range(1, _OPEN_ATTEMPTS + 1):
            try:
                await asyncio.wait_for(self._open(), _OPEN_TIMEOUT_S)
                return self
            except BaseException as error:
                await self.close()
                if attempt == _OPEN_ATTEMPTS or not isinstance(error, Exception):
                    raise
                await asyncio.sleep(_RETRY_PAUSE_S)

    async def __aexit__(self, *_exc) -> None:
        await self.close()

    async def _open(self) -> None:
        group, info = await find_source(self.kind, self.name_contains)
        self.name = group.display_name
        settings = MediaCaptureInitializationSettings()
        settings.source_group = group
        settings.sharing_mode = MediaCaptureSharingMode.SHARED_READ_ONLY
        settings.memory_preference = MediaCaptureMemoryPreference.CPU
        settings.streaming_capture_mode = StreamingCaptureMode.VIDEO
        self._capture = MediaCapture()
        await self._capture.initialize_async(settings)
        source = self._capture.frame_sources[info.id]
        self._reader = await self._capture.create_frame_reader_async(source)
        status = await self._reader.start_async()
        if status != MediaFrameReaderStartStatus.SUCCESS:
            raise CameraError(f"{self.kind} camera did not start: {status.name}")

    async def close(self) -> None:
        reader, self._reader = self._reader, None
        capture, self._capture = self._capture, None
        if reader is not None:
            try:
                await asyncio.wait_for(_stop(reader), 3.0)
            except Exception:
                pass
            reader.close()
        if capture is not None:
            capture.close()

    def try_read(self) -> Frame | None:
        """Newest frame not returned before, or None."""
        reference = self._reader.try_acquire_latest_frame()
        if reference is None:
            return None
        try:
            video = reference.video_media_frame
            if video is None or video.software_bitmap is None:
                return None
            stamp = reference.system_relative_time
            if stamp == self._last_stamp:
                return None
            self._last_stamp = stamp
            return Frame(_to_bgr(video.software_bitmap), stamp)
        finally:
            reference.close()

    async def collect(self, seconds: float, limit: int = 200) -> list[Frame]:
        frames: list[Frame] = []
        end = time.monotonic() + seconds
        while time.monotonic() < end and len(frames) < limit:
            frame = self.try_read()
            if frame is not None:
                frames.append(frame)
            await asyncio.sleep(0.015)
        return frames

    async def wait_first_frame(self) -> None:
        end = time.monotonic() + _FIRST_FRAME_TIMEOUT_S
        while time.monotonic() < end:
            if self.try_read() is not None:
                return
            await asyncio.sleep(0.02)
        raise CameraError(f"{self.kind} camera delivered no frames")


async def _stop(reader) -> None:
    await reader.stop_async()


def _to_bgr(bitmap) -> np.ndarray:
    converted = SoftwareBitmap.convert(bitmap, BitmapPixelFormat.BGRA8)
    try:
        width, height = converted.pixel_width, converted.pixel_height
        buffer = Buffer(width * height * 4)
        converted.copy_to_buffer(buffer)
        pixels = np.frombuffer(memoryview(buffer), dtype=np.uint8)
        return pixels.reshape(height, width, 4)[:, :, :3].copy()
    finally:
        converted.close()


def lit_frames(frames: list[Frame]) -> list[Frame]:
    """Keep the illuminated infrared frames.

    Windows Hello infrared cameras alternate: one frame with the IR lamp on, one
    with it off. Only lit frames are usable. If a camera does not alternate, all
    frames are returned.
    """
    if len(frames) < 2:
        return frames
    levels = [float(f.image.mean()) for f in frames]
    low, high = min(levels), max(levels)
    if high - low < 20 or high < 2 * low:
        return frames
    middle = (low + high) / 2
    return [f for f, level in zip(frames, levels) if level > middle]


def spread(items: list, count: int) -> list:
    """Pick up to `count` items spread evenly across the list."""
    if len(items) <= count:
        return items
    if count == 1:
        return [items[-1]]
    step = (len(items) - 1) / (count - 1)
    return [items[round(i * step)] for i in range(count)]


async def grab_burst(kind: str, name_contains: str, count: int, settle_s: float) -> list[Frame]:
    """Open a camera, let it settle, return a few usable frames, close it."""
    async with CameraStream(kind, name_contains) as stream:
        await stream.wait_first_frame()
        await stream.collect(settle_s)  # discard while exposure adjusts
        frames = await stream.collect(0.7)
    if kind == INFRARED:
        frames = lit_frames(frames)
    if not frames:
        raise CameraError(f"{kind} camera delivered no usable frames")
    return spread(frames, count)
