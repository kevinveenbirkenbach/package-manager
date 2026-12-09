from __future__ import annotations

import fcntl
import os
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
    """
    folder, name = os.path.split(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f".{name}.lock"), "w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
