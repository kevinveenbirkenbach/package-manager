from __future__ import annotations

import contextlib
import os
import shutil
import tempfile
from collections.abc import Iterator
from contextvars import ContextVar
from typing import Optional

from pkgmgr.core.text import visible

Texts = dict[str, list[Optional[bytes]]]
_NOTES: ContextVar[Texts | None] = ContextVar("pkgmgr_release_notes", default=None)


def content_of(path: str) -> bytes | None:
    """
    Returns:
        What the file holds, None when it is not there.
    """
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read()


@contextlib.contextmanager
def noted_in(notes: Texts) -> Iterator[None]:
    """
    Args:
        notes: every text a file had so far, by its path, which is relative to the
            working directory and leads through no link. It gets what write_bytes
            writes in here.
    """
    token = _NOTES.set(notes)
    try:
        yield
    finally:
        _NOTES.reset(token)


def _note(path: str, content: bytes, notes: Texts) -> None:
    """
    Raises:
        RuntimeError: the file holds none of its known texts, so somebody else has
            changed it; it stays.
    """
    now = content_of(path)
    if now not in notes.setdefault(path, [now]):
        raise RuntimeError(
            f"Somebody changed {visible(path)} while the release was running, so it "
            "stopped before it wrote that file."
        )
    notes[path].append(content)


def _create(path: str, content: bytes) -> None:
    """
    Raises:
        FileExistsError: somebody else has made the file by now; it stays.
        OSError: it cannot be written; nothing is left of it.
    """
    with open(path, "xb") as f:
        try:
            f.write(content)
            f.flush()
        except BaseException:
            os.remove(path)
            raise


def write_bytes(path: str, content: bytes) -> None:
    """
    Args:
        path: a file of the repository, also behind a link, or a new one.
        content: what it holds from now on.

    Raises:
        OSError: it cannot be written, as on a full disk; a file that was there is
            as before.
        RuntimeError: as _note raises it.
    """
    target = os.path.realpath(path)
    notes = _NOTES.get()
    if notes is not None:
        # Exception: noted before it is written; after Ctrl-C between the two the
        # other order would take the new text for that of somebody else.
        _note(os.path.relpath(target), content, notes)
    if not os.path.exists(target):
        _create(target, content)
        return
    folder, name = os.path.split(target)
    handle, new = tempfile.mkstemp(prefix=f".{name}.", dir=folder)
    try:
        with open(handle, "wb") as f:
            f.write(content)
        shutil.copymode(target, new)
        os.replace(new, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(new)
        raise


def write_text(path: str, content: str) -> None:
    """
    Args:
        path: a file of the repository, which keeps the line end of its first
            line, or a new one.
        content: its whole new text, each line ended by a line feed alone.

    Raises:
        OSError: as write_bytes raises it.
        RuntimeError: as write_bytes raises it.
    """
    line_end = "\n"
    if os.path.exists(path):
        with open(path, "rb") as f:
            line_end = "\r\n" if f.readline().endswith(b"\r\n") else "\n"
    write_bytes(path, content.replace("\n", line_end).encode("utf-8"))
