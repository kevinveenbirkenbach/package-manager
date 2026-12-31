from __future__ import annotations

import os
import pty
import select
import signal
import sys
import termios
import time
import unittest
from collections.abc import Callable

PATIENCE_S = 20
QUIET_S = 0.4
SOON_S = 5
STOPPED = "[the job has stopped]"


def _work(job: Callable[[], None]) -> None:
    code = 1
    try:
        sys.stdin = os.fdopen(0, closefd=False)
        sys.stdout = os.fdopen(1, "w", 1, closefd=False)
        sys.stderr = os.fdopen(2, "w", 1, closefd=False)
        job()
        code = 0
    except KeyboardInterrupt:
        code = 128 + signal.SIGINT
    except SystemExit as ended:
        code = ended.code
    finally:
        os._exit(code)


def _start(job: Callable[[], None], in_front: bool) -> int:
    pid = os.fork()
    if pid == 0:
        os.setpgid(0, 0)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        signal.signal(signal.SIGQUIT, signal.SIG_DFL)
        signal.signal(signal.SIGTTOU, signal.SIG_DFL)
        while in_front and os.tcgetpgrp(0) != os.getpid():
            time.sleep(0.01)
        _work(job)
    os.setpgid(pid, pid)
    return pid


def _shell(job: Callable[[], None], in_front: bool) -> tuple[int, int]:
    """
    Args:
        job: the only command of this shell, which leads the session.
        in_front: whether the job starts with the terminal, as without "&". When it
            has stopped, "bg" lets it go on without the terminal, whose echo this
            shell turns off then, as "read -s" does, and anything else brings it
            to the front.

    Returns:
        The exit code, or the signal that ended the job, as a negative number, and
        the group that had the terminal then, 0 for the one of this shell.
    """
    for number in (signal.SIGINT, signal.SIGQUIT, signal.SIGTTOU):
        signal.signal(number, signal.SIG_IGN)
    pid = _start(job, in_front)
    if in_front:
        os.tcsetpgrp(0, pid)
    while True:
        _, status = os.waitpid(pid, os.WUNTRACED)
        if not os.WIFSTOPPED(status):
            code, front = os.waitstatus_to_exitcode(status), os.tcgetpgrp(0)
            return code, 0 if front == os.getpgrp() else front
        os.tcsetpgrp(0, os.getpgrp())
        os.write(1, f"{STOPPED}\n".encode())
        if not os.read(0, 100).startswith(b"bg"):
            os.tcsetpgrp(0, pid)
        else:
            settings = termios.tcgetattr(0)
            settings[3] &= ~termios.ECHO
            termios.tcsetattr(0, termios.TCSANOW, settings)
        os.killpg(pid, signal.SIGCONT)


class Shell:
    """
    Attributes:
        shown: all that the terminal has shown.
        code: how the job ended, as _shell returns it. None while it runs.
        front: who had the terminal then, as _shell returns it.
    """

    def __init__(
        self, test: unittest.TestCase, job: Callable[[], None], in_front: bool
    ) -> None:
        self.shown = ""
        self.code: int | None = None
        self.front = 0
        self._seen = 0
        self._told, tell = os.pipe()
        self._pid, self._terminal = pty.fork()
        if self._pid == 0:
            try:
                code, front = _shell(job, in_front)
                os.write(tell, f"{code} {front}".encode())
            finally:
                os._exit(0)
        os.close(tell)
        test.addCleanup(self._close)

    def close(self) -> None:
        """Takes the terminal away, as when somebody closes the window."""
        os.close(self._terminal)
        self._terminal = -1

    def _close(self) -> None:
        if self._terminal >= 0:
            self.close()
        os.close(self._told)
        os.kill(self._pid, signal.SIGKILL)
        os.waitpid(self._pid, 0)

    def _read(self) -> bool:
        """
        Returns:
            Whether there was something to read before it was quiet.
        """
        ready, _, _ = select.select([self._terminal], [], [], QUIET_S)
        if ready:
            try:
                self.shown += os.read(self._terminal, 4096).decode("utf-8", "replace")
            except OSError:
                return False
        return bool(ready)

    def next(self, wanted: Callable[[str], list[str]]) -> list[str]:
        """
        Args:
            wanted: finds in a text what this waits for.

        Returns:
            What it finds in all that was shown since the last call, once the
            terminal is quiet. Nothing when the job ends before.
        """
        until = time.monotonic() + PATIENCE_S
        found: list[str] = []
        while time.monotonic() < until:
            is_busy = self._read()
            found = wanted(self.shown[self._seen :])
            if is_busy:
                continue
            if found or self.has_ended():
                break
        self._seen = len(self.shown)
        return found

    def becomes(self, flag: int, wanted: bool) -> bool:
        """
        Args:
            flag: one of the local flags of a terminal.
            wanted: how it has to be set.

        Returns:
            Whether it is set like that soon.
        """
        until = time.monotonic() + SOON_S
        while self.is_set(flag) != wanted and time.monotonic() < until:
            time.sleep(0.01)
        return self.is_set(flag) == wanted

    def has_ended(self) -> bool:
        if self.code is None and select.select([self._told], [], [], 0)[0]:
            told = os.read(self._told, 100).split()
            self.code, self.front = map(int, told) if told else (1, 0)
        return self.code is not None

    def type(self, text: str) -> None:
        os.write(self._terminal, text.encode())

    def group_in_front(self) -> int:
        return os.tcgetpgrp(self._terminal)

    def is_set(self, flag: int) -> bool:
        """
        Args:
            flag: a local one of termios, such as ECHO.
        """
        return bool(termios.tcgetattr(self._terminal)[3] & flag)
