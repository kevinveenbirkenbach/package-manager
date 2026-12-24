from __future__ import annotations

import contextlib
import os
import shutil
import tempfile


def write_bytes(path: str, content: bytes) -> None:
    """
    Args:
        path: a file of the repository, also behind a link, or a new one.
        content: what it holds from now on.

    Raises:
        OSError: it cannot be written, as on a full disk; a file that was there is
            as before.
    """
    if not os.path.exists(path):
        with open(path, "wb") as f:
            f.write(content)
        return
    target = os.path.realpath(path)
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
    """
    line_end = "\n"
    if os.path.exists(path):
        with open(path, "rb") as f:
            line_end = "\r\n" if f.readline().endswith(b"\r\n") else "\n"
    write_bytes(path, content.replace("\n", line_end).encode("utf-8"))
