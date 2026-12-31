from __future__ import annotations

import fcntl
import os
import re
import stat
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager

SIDECAR = re.compile(r"^\..+\.lock$")


@contextmanager
def locked(path: str) -> Iterator[None]:
    """
    Args:
        path: the file whose read-modify-replace sequence is serialized.

    Yields:
        While this process holds an exclusive lock on ``.<name>.lock`` next
        to path; a separate file, because ``os.replace`` swaps path's inode.

    Raises:
        OSError: path is itself a ``.<name>.lock`` sidecar, whose replacement
            would split the lock of its file in two; or the lock file is a
            symlink or no regular file. The lock file is never followed,
            truncated or written. It is opened for writing because flock on
            NFS needs that, and without blocking so a FIFO there is refused
            instead of waited on.
    """
    folder, name = os.path.split(os.path.abspath(path))
    if SIDECAR.match(name):
        raise OSError(f"{path} is a lock sidecar; refusing to lock or replace it")
    os.makedirs(folder, exist_ok=True)
    lock_path = os.path.join(folder, f".{name}.lock")
    fd = os.open(
        lock_path,
        os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
        0o600,
    )
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(f"{lock_path} is no regular file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def write_atomic(path: str, text: str, mode: int | None = None) -> None:
    """
    Args:
        path: the file to replace; a new one gets 0600, and an existing one
            keeps its permissions unless mode is given.
        text: the complete new content, written to a temporary file in the
            same folder, flushed to disk, then renamed over path, so an
            interrupted write leaves the old file whole.
        mode: when given, the permission bits the new file gets, whatever is
            at path already; for content that must stay for its owner alone.
    """
    folder, name = os.path.split(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=f".{name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            if mode is not None:
                os.fchmod(fd, stat.S_IMODE(mode))
            elif os.path.exists(path):
                os.fchmod(fd, stat.S_IMODE(os.stat(path).st_mode))
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
