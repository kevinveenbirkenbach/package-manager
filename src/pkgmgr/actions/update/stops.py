from __future__ import annotations

import signal
from collections.abc import Iterator
from contextlib import contextmanager
from typing import NoReturn

from pkgmgr.actions.update.terminal import PASSED_ON

STOPS = (signal.SIGINT, signal.SIGTERM)
HELD_BACK = (*STOPS, *PASSED_ON)


def ignore() -> None:
    """Ignores STOPS. Raises one before, as Python complains of any still unseen."""
    for number in STOPS:
        signal.signal(number, lambda _number, _frame: None)
    signal.raise_signal(signal.SIGTERM)
    for number in STOPS:
        signal.signal(number, signal.SIG_IGN)


def heed(raised: dict[signal.Signals, BaseException]) -> list[BaseException]:
    """
    Args:
        raised: what each of STOPS raises. Only the first one that comes does, so
            that no second one breaks off what takes half done things away.

    Returns:
        What was raised, as Python drops an exception that comes in a finalizer.
    """
    came = []

    def stop(number: int, _frame: object) -> NoReturn:
        ignore()
        came.append(raised[signal.Signals(number)])
        raise came[0]

    for number in raised:
        if signal.getsignal(number) != signal.SIG_IGN:
            signal.signal(number, stop)
    return came


@contextmanager
def held_back() -> Iterator[None]:
    signal.pthread_sigmask(signal.SIG_BLOCK, HELD_BACK)
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, HELD_BACK)
