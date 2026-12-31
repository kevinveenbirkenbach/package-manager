from __future__ import annotations

from collections.abc import Callable

_waits: list[Callable[[], None]] = []


def wait_with(wait: Callable[[], None]) -> None:
    """
    Args:
        wait: returns when every earlier task is done that another process works
            on at the same time.
    """
    _waits[:] = [wait]


def wait_for_turn() -> None:
    for wait in _waits:
        wait()
