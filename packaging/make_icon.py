"""Draw the program icon (an eye on a blue tile) and write packaging/icon.ico.

Run: .venv\\Scripts\\python.exe packaging\\make_icon.py
Uses OpenCV and NumPy, which the program needs anyway. The .ico holds PNG
images, which Windows Vista and later read.
"""

import struct
from pathlib import Path

import cv2
import numpy as np

SIZES = (16, 24, 32, 48, 64, 128, 256)
BLUE = (192, 101, 21, 255)  # BGRA, #1565C0
WHITE = (255, 255, 255, 255)
DARK = (77, 35, 13, 255)


def draw(size: int = 1024) -> np.ndarray:
    image = np.zeros((size, size, 4), np.uint8)
    margin, radius = size // 16, size // 5
    a, b = margin, size - margin
    cv2.rectangle(image, (a + radius, a), (b - radius, b), BLUE, -1)
    cv2.rectangle(image, (a, a + radius), (b, b - radius), BLUE, -1)
    for x in (a + radius, b - radius):
        for y in (a + radius, b - radius):
            cv2.circle(image, (x, y), radius, BLUE, -1, cv2.LINE_AA)
    centre = size // 2
    # The eye: two circle arcs make an almond shape.
    eye = np.zeros((size, size), np.uint8)
    offset = int(size * 0.30)
    reach = int(size * 0.45)
    cv2.circle(eye, (centre, centre + offset), reach, 255, -1, cv2.LINE_AA)
    upper = np.zeros_like(eye)
    cv2.circle(upper, (centre, centre - offset), reach, 255, -1, cv2.LINE_AA)
    almond = cv2.min(eye, upper)
    image[almond > 127] = WHITE
    cv2.circle(image, (centre, centre), int(size * 0.15), BLUE, -1, cv2.LINE_AA)
    cv2.circle(image, (centre, centre), int(size * 0.075), DARK, -1, cv2.LINE_AA)
    cv2.circle(image, (centre + size // 22, centre - size // 22), size // 36, WHITE, -1, cv2.LINE_AA)
    return image


def write_ico(path: Path) -> None:
    big = draw()
    images = []
    for size in SIZES:
        small = cv2.resize(big, (size, size), interpolation=cv2.INTER_AREA)
        ok, data = cv2.imencode(".png", small)
        if not ok:
            raise RuntimeError("PNG encoding failed")
        images.append((size, data.tobytes()))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        side = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    path.write_bytes(header + entries + blobs)


if __name__ == "__main__":
    target = Path(__file__).with_name("icon.ico")
    write_ico(target)
    print(f"wrote {target} ({target.stat().st_size} bytes)")
