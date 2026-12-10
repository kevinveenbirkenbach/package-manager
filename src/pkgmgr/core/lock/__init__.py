from __future__ import annotations

import fcntl
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def locked(path: str) -> Iterator[None]:
    """
    Args:
        path: the file whose read-modify-replace sequence is serialized.

    Yields:
        While this process holds an exclusive lock on ``.<name>.lock`` next
        to path; a separate file, because ``os.replace`` swaps path's inode.

    Raises:
        OSError: the lock file is a symlink or no regular file; it is never
            followed, truncated or written. It is opened for writing because
            flock on NFS needs that, and without blocking so a FIFO there is
            refused instead of waited on.
    """
    folder, name = os.path.split(os.path.abspath(path))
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
