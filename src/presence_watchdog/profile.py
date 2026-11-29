"""The owner's face profile.

Stored: only embeddings (lists of 128 numbers), never pictures. This is still
biometric data, so the file is encrypted with Windows DPAPI (readable only by
the same Windows user on the same machine) and kept in data/, which git ignores.

Samples are grouped in training sessions, so that one session can be removed
again. Profiles written by version 0.1.0 have no sessions; they load as one.
The previous version of the file is kept as a backup.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import win32crypt

from .cameras import COLOR, INFRARED

KINDS = (COLOR, INFRARED)


@dataclass(frozen=True)
class Session:
    id: int
    created: str
    label: str


@dataclass
class OwnerProfile:
    color: np.ndarray  # shape (n, 128)
    infrared: np.ndarray  # shape (m, 128)
    color_session: np.ndarray  # shape (n,), session id of each sample
    infrared_session: np.ndarray
    sessions: list[Session]

    def templates(self, kind: str) -> np.ndarray:
        return {COLOR: self.color, INFRARED: self.infrared}[kind]

    def session_ids(self, kind: str) -> np.ndarray:
        return {COLOR: self.color_session, INFRARED: self.infrared_session}[kind]

    def count(self, session_id: int, kind: str) -> int:
        return int(np.sum(self.session_ids(kind) == session_id))

    @property
    def created(self) -> str:
        return self.sessions[0].created if self.sessions else ""


def _stack(vectors) -> np.ndarray:
    if len(vectors) == 0:
        return np.empty((0, 128), dtype=np.float32)
    return np.stack(list(vectors)).astype(np.float32)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_profile(color: list, infrared: list, label: str = "Training from scratch") -> OwnerProfile:
    return OwnerProfile(
        _stack(color),
        _stack(infrared),
        np.ones(len(color), dtype=np.int32),
        np.ones(len(infrared), dtype=np.int32),
        [Session(1, _now(), label)],
    )


def add_session(profile: OwnerProfile, color: list, infrared: list, label: str) -> OwnerProfile:
    """A new profile with these samples added. The original is not changed."""
    if not color and not infrared:
        raise ValueError("There are no new samples to add")
    number = max((s.id for s in profile.sessions), default=0) + 1
    return OwnerProfile(
        np.concatenate([profile.color, _stack(color)]),
        np.concatenate([profile.infrared, _stack(infrared)]),
        np.concatenate([profile.color_session, np.full(len(color), number, dtype=np.int32)]),
        np.concatenate([profile.infrared_session, np.full(len(infrared), number, dtype=np.int32)]),
        [*profile.sessions, Session(number, _now(), label)],
    )


def remove_session(profile: OwnerProfile, session_id: int) -> OwnerProfile:
    if all(s.id != session_id for s in profile.sessions):
        raise ValueError("That training session does not exist")
    if len(profile.sessions) == 1:
        raise ValueError("This is the only training session. Train from scratch or delete the face data instead.")
    keep_color = profile.color_session != session_id
    keep_infrared = profile.infrared_session != session_id
    return OwnerProfile(
        profile.color[keep_color],
        profile.infrared[keep_infrared],
        profile.color_session[keep_color],
        profile.infrared_session[keep_infrared],
        [s for s in profile.sessions if s.id != session_id],
    )


def _encode(profile: OwnerProfile) -> bytes:
    buffer = io.BytesIO()
    np.savez(
        buffer,
        color=profile.color,
        infrared=profile.infrared,
        color_session=profile.color_session,
        infrared_session=profile.infrared_session,
        sessions=np.array(json.dumps([[s.id, s.created, s.label] for s in profile.sessions])),
        created=np.array(profile.created),  # still read by version 0.1.0
    )
    return win32crypt.CryptProtectData(buffer.getvalue(), "PresenceWatchdog", None, None, None, 0)


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def save_profile(profile: OwnerProfile, path: Path, backup: Path | None = None) -> None:
    if backup is not None and path.exists():
        _write(backup, path.read_bytes())
    _write(path, _encode(profile))


def load_profile(path: Path) -> OwnerProfile:
    if not path.exists():
        raise FileNotFoundError("No face profile yet. Train your face first (Training page).")
    _, plain = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 0)
    with np.load(io.BytesIO(plain), allow_pickle=False) as data:
        color, infrared = data["color"], data["infrared"]
        if "sessions" in data.files:
            return OwnerProfile(
                color,
                infrared,
                data["color_session"],
                data["infrared_session"],
                [Session(*item) for item in json.loads(str(data["sessions"]))],
            )
        return OwnerProfile(
            color,
            infrared,
            np.ones(len(color), dtype=np.int32),
            np.ones(len(infrared), dtype=np.int32),
            [Session(1, str(data["created"]), "First enrolment")],
        )


def restore_backup(path: Path, backup: Path) -> None:
    """Swap the current profile and the backup, so a restore can be undone."""
    if not backup.exists():
        raise FileNotFoundError("There is no earlier version to restore")
    previous = backup.read_bytes()
    if path.exists():
        _write(backup, path.read_bytes())
    else:
        backup.unlink()
    _write(path, previous)


def delete_profile(path: Path, backup: Path) -> None:
    """Erase the face data, backup included."""
    path.unlink(missing_ok=True)
    backup.unlink(missing_ok=True)
