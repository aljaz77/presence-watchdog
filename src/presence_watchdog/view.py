"""Can the cameras still see the room? Notices a covered lens and a changed view.

Without this a covered camera looks like an empty chair. Two signs are used:
- blind: almost no detail anywhere (tape, a finger, a closed shutter), unless the
  known background is still faintly there because the light went off;
- changed: hardly any of the known background is left (a picture held in front of
  the lens, the lid tilted away).

The background is a small, blurred-out picture kept in memory only.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

_WIDTH, _HEIGHT = 160, 90  # working size; averaging also removes most noise
_COLUMNS, _ROWS = 8, 5
_BLOCK_W, _BLOCK_H = _WIDTH // _COLUMNS, _HEIGHT // _ROWS
_SHIFT = 3  # pixels a block may move (a shaking desk)

BLOCK_DETAIL = 2.0  # grey levels; a block with less is plain
MIN_DETAILED = 0.10  # share of blocks; a view with less is blind
BLOCK_MATCH = 0.6  # correlation from which a block counts as unchanged
MIN_UNCHANGED = 0.2  # share of the known background; less means "changed"
MIN_DIMMED = 0.5  # with this much of the background left, it is only dark
MIN_BACKGROUND_BLOCKS = 5  # with fewer there is nothing reliable to compare


@dataclass(frozen=True)
class ViewReport:
    detailed: float  # share of blocks with detail
    unchanged: float | None  # share of the known background still there; None = unknown

    @property
    def blind(self) -> bool:
        dimmed = self.unchanged is not None and self.unchanged >= MIN_DIMMED
        return self.detailed < MIN_DETAILED and not dimmed

    @property
    def changed(self) -> bool:
        return self.unchanged is not None and self.unchanged < MIN_UNCHANGED

    @property
    def bad(self) -> bool:
        return self.blind or self.changed


def _detail(images: list[np.ndarray]) -> np.ndarray:
    """The fine structure of the averaged pictures, without brightness."""
    small = [cv2.resize(i, (_WIDTH, _HEIGHT), interpolation=cv2.INTER_AREA) for i in images]
    grey = np.mean([s.astype(np.float32).mean(axis=2) for s in small], axis=0)
    return grey - cv2.GaussianBlur(grey, (0, 0), 3)


def _blocks():
    for row in range(_ROWS):
        for column in range(_COLUMNS):
            yield row, column, row * _BLOCK_H, column * _BLOCK_W


class CameraView:
    """What one camera normally sees."""

    def __init__(self):
        self._known: np.ndarray | None = None
        self._usable = np.zeros((_ROWS, _COLUMNS), dtype=bool)

    def look(self, images: list[np.ndarray], people: list[tuple[float, float]] = ()) -> ViewReport:
        """Judge the view, then remember it if it is a good one.

        `people` are (left, right) shares of the picture width taken up by
        somebody: they will move, so they are not background.
        """
        detail = _detail(images)
        spread = np.zeros((_ROWS, _COLUMNS), dtype=np.float32)
        for row, column, y, x in _blocks():
            spread[row, column] = detail[y:y + _BLOCK_H, x:x + _BLOCK_W].std()
        detailed = spread >= BLOCK_DETAIL
        report = ViewReport(float(detailed.mean()), self._unchanged(detail))
        # Somebody recognisable in the picture proves that the lens is free, so
        # the laptop may have been moved: accept the new view.
        if report.detailed >= MIN_DETAILED and (people or not report.changed):
            self._known = detail
            self._usable = detailed
            for left, right in people:
                first, last = int(left * _COLUMNS), int(np.ceil(right * _COLUMNS))
                self._usable[:, max(first, 0):max(last, 0)] = False
        return report

    def _unchanged(self, detail: np.ndarray) -> float | None:
        if self._known is None or self._usable.sum() < MIN_BACKGROUND_BLOCKS:
            return None
        around = cv2.copyMakeBorder(detail, _SHIFT, _SHIFT, _SHIFT, _SHIFT, cv2.BORDER_REPLICATE)
        same = 0
        for row, column, y, x in _blocks():
            if not self._usable[row, column]:
                continue
            block = self._known[y:y + _BLOCK_H, x:x + _BLOCK_W]
            window = around[y:y + _BLOCK_H + 2 * _SHIFT, x:x + _BLOCK_W + 2 * _SHIFT]
            if window.std() < BLOCK_DETAIL / 4:
                continue  # plain now: correlation would be meaningless
            score = cv2.matchTemplate(window, block, cv2.TM_CCOEFF_NORMED).max()
            same += bool(score >= BLOCK_MATCH)
        return same / int(self._usable.sum())


class RoomView:
    """Both cameras together."""

    def __init__(self):
        self._cameras: dict[str, CameraView] = {}

    def reset(self) -> None:
        """Forget the background, for example after sleep: the laptop may be
        somewhere else."""
        self._cameras.clear()

    def look(self, pictures: dict[str, tuple[list, list]]) -> dict[str, ViewReport]:
        """`pictures`: per working camera the images and the people in them."""
        return {
            kind: self._cameras.setdefault(kind, CameraView()).look(images, people)
            for kind, (images, people) in pictures.items()
            if images
        }


def blocked(reports: dict[str, ViewReport]) -> bool:
    """One camera that still sees the room is enough to notice somebody."""
    return bool(reports) and all(report.bad for report in reports.values())
