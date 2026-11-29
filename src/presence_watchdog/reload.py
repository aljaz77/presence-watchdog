"""Let a running watchdog pick up new settings and a retrained face."""

from __future__ import annotations

from pathlib import Path
from typing import Callable


def _stamp(path: Path):
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


class Watched:
    """A value loaded from a file and reloaded when the file changes.

    A file that cannot be loaded keeps the previous value and reports the error
    once. A deleted file gives None when `forget_when_deleted` is set (used for
    the face profile: deleted face data must not stay in use).
    """

    def __init__(self, path: Path, load: Callable[[Path], object], forget_when_deleted: bool = False):
        self.path = path
        self._load = load
        self._forget = forget_when_deleted
        self._stamp = _stamp(path)
        self.value = load(path)

    def poll(self) -> tuple[bool, str]:
        """(changed, error message)."""
        stamp = _stamp(self.path)
        if stamp == self._stamp:
            return False, ""
        self._stamp = stamp
        if stamp is None and self._forget:
            self.value = None
            return True, ""
        try:
            self.value = self._load(self.path)
        except Exception as error:
            return False, str(error)
        return True, ""
