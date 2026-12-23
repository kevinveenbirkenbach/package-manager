from __future__ import annotations

import signal
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

from pkgmgr.actions.branch.sweep import classify
from pkgmgr.core.git.errors import GitRunError


@contextmanager
def merge_check_times_out(sha: str) -> Iterator[None]:
    """
    Args:
        sha: the tip of the branch whose merge check git does not finish.
    """
    real_git = classify._git

    def timing_out(args: list[str], cwd: str) -> str:
        if args[0] == "cherry" and sha in args:
            raise GitRunError("git cherry timed out after 60 s")
        return real_git(args, cwd)

    with patch.object(classify, "_git", side_effect=timing_out):
        yield


@contextmanager
def time_limit(seconds: int) -> Iterator[None]:
    """
    Args:
        seconds: how long the block may run; it must run in the main thread.

    Raises:
        AssertionError: the block was still running after that time.
    """

    def expire(*_args: object) -> None:
        raise AssertionError(f"still running after {seconds} seconds")

    previous = signal.signal(signal.SIGALRM, expire)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
