from __future__ import annotations

import os
import signal
import sys
import termios
import time
from contextlib import suppress
from threading import Thread
from typing import Any, NoReturn

from pkgmgr.actions.update.programs import is_alive, may_read, read_again, tell

ASKS = (signal.SIGTTIN, signal.SIGTTOU)
KEYS = (signal.SIGINT, signal.SIGQUIT, signal.SIGTSTP)
PASSED_ON = (signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP)
SET_BACK_S = 1
AT_ONCE_S = 0.01
SOON_S = 0.05
AGAIN_S = 0.5
IS_OPEN = "\n{} waits for the answer to its question above.\n"


def _opened() -> int | None:
    try:
        return os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
    except OSError:
        return None


def _stop_at(key: signal.Signals) -> NoReturn:
    """
    Args:
        key: Ctrl-Z, which the programs of a worker ignore, so that it stops for them.
            A git that heeds it sets the terminal back when it is stopped in the
            background. That shows what somebody types for another one, and throws
            away the first half of it.
    """
    signal.pthread_sigmask(signal.SIG_BLOCK, signal.valid_signals())
    while True:
        signal.sigwait({key})
        os.kill(os.getpid(), signal.SIGSTOP)


class Terminal:
    """
    Attributes:
        asking: the workers that the system has stopped, because one of their
            programs read from the terminal or changed how it is set, as for a
            password. Each with the signal that did it. It goes on when the terminal
            is lent to it.
        holder: the worker that has the terminal, None without one. Each worker
            leads a process group, and all others are in the background.
        pause: how long to wait before the next look at the workers. A short one
            while there is a terminal, because sudo shows its question before it
            stops, and until then the echo is on.
    """

    def __init__(self) -> None:
        self._tty: int | None = None
        self._groups: set[int] = set()
        self._lent: set[int] = set()
        self.asking: dict[int, int] = {}
        self.holder: int | None = None
        self.pause = AGAIN_S
        self._passed_on: list[signal.Signals] = []
        self._before: list[Any] = []
        self._is_alone = False
        self._is_ending = False
        self._is_interrupted = False
        self._patience = SET_BACK_S
        self._until = 0.0

    def open(self) -> bool:
        """
        Returns:
            Whether several workers may run at the same time. Not when there is a
            terminal that this process cannot lend: it runs in the background, it
            is the first program of a container, whose group cannot get a signal,
            or the system cannot tell which worker has stopped.
        """
        self._tty = _opened()
        if self._tty is None:
            return True
        own = os.getpgrp()
        if own <= 1 or self._in_front() != own or not hasattr(os, "waitid"):
            os.close(self._tty)
            self._tty = None
            return False
        signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGTTOU])
        self._before = self._attributes()
        self.pause = SOON_S
        self._is_alone = sys.stdout.isatty() and sys.stderr.isatty()
        for number in PASSED_ON:
            if signal.getsignal(number) == signal.SIG_DFL:
                signal.signal(number, self._pass_on)
                self._passed_on.append(number)
        return True

    def close(self) -> None:
        if self._tty is None:
            return
        self.take_back()
        for number in self._passed_on:
            signal.signal(number, signal.SIG_DFL)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGTTOU])
        os.close(self._tty)
        self._tty = None

    def end(self, is_interrupted: bool) -> None:
        """
        Args:
            is_interrupted: whether the workers end because of Ctrl-C, which the
                terminal gives to one group alone. Here every other one gets it.
        """
        self.pause = AGAIN_S
        self._is_ending = True
        self._is_interrupted = is_interrupted
        if is_interrupted:
            tell(self._groups, signal.SIGINT)
        else:
            self.take_back()

    def go_on(self) -> None:
        """Lets stopped workers end. After Ctrl-C they set the terminal back first."""
        if not self._is_interrupted:
            for worker in self._groups:
                with suppress(ProcessLookupError):
                    os.kill(worker, signal.SIGCONT)
        elif self.holder is None:
            for group in [*self.asking][:1]:
                self.lend(group)

    def leave(self) -> None:
        """In a new worker: gives it a group of its own, which waits for its turn."""
        waits_for = {*PASSED_ON}
        if self._tty is not None:
            os.setpgid(0, 0)
            for number in (*self._passed_on, *ASKS):
                signal.signal(number, signal.SIG_DFL)
            if signal.SIGTSTP in self._passed_on:
                signal.signal(signal.SIGTSTP, signal.SIG_IGN)
                Thread(target=_stop_at, args=[signal.SIGTSTP], daemon=True).start()
                waits_for.remove(signal.SIGTSTP)
            waits_for.add(signal.SIGTTOU)
            os.close(self._tty)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, waits_for)

    def add(self, pid: int) -> None:
        """
        Args:
            pid: a new worker, which may not have come to leave yet.
        """
        if self._tty is not None:
            with suppress(OSError):
                os.setpgid(pid, pid)
            self._groups.add(pid)

    def remove(self, pid: int) -> None:
        """
        Args:
            pid: a worker that has ended.
        """
        if self.holder == pid or pid in self.asking:
            self._let_end(pid, time.monotonic() + SET_BACK_S)
        self.take_back_from(pid)
        self._groups.discard(pid)
        self.asking.pop(pid, None)
        self._patience, self._until = SET_BACK_S, 0.0
        if is_alive(pid):
            read_again(pid)
            until = time.monotonic() + SET_BACK_S
            while may_read(pid) and time.monotonic() < until:
                time.sleep(AT_ONCE_S)

    def listen(self) -> None:
        for group in self._groups:
            with suppress(ChildProcessError):
                stopped = os.waitid(os.P_PID, group, os.WSTOPPED | os.WNOHANG)
                if stopped and stopped.si_status in ASKS:
                    self.asking[group] = stopped.si_status
                    self._lend_again(group)
                elif stopped:
                    self.pressed(group, signal.SIGTSTP)

    def _lend_again(self, group: int) -> None:
        """
        Args:
            group: a worker that asks. Another program may have moved the terminal
                away from it, as a shell below an earlier worker does when it ends.
        """
        if self.holder == group:
            if self._in_front() in self._lent:
                self.lend(group)
            else:
                self.take_back()

    def pressed(self, pid: int, number: int) -> None:
        """
        Args:
            pid: a worker that got a signal.
            number: the signal. When a key sent it to the worker that has the
                terminal, it was meant for this process and its group as well.
        """
        if self.holder == pid and number in KEYS and not self._is_ending:
            os.killpg(os.getpgrp(), number)

    def is_ready(self, pid: int) -> bool:
        """
        Args:
            pid: a worker whose turn it is.

        Returns:
            Whether the terminal can be lent to it. As long as it does not ask, only
            when nobody reads what this process writes: "less" needs the keyboard.
            When it asks and this process is in the background, that stops here, as
            the worker did, until somebody brings it to the front. Where nothing
            stops it, nobody can, and the question has to fail.
        """
        if self._tty is None or self.holder is not None:
            return False
        if self._in_front() == os.getpgrp():
            return self._is_alone or pid in self.asking
        if pid not in self.asking:
            return False
        if self._in_front():
            start = time.monotonic()
            os.killpg(os.getpgrp(), signal.SIGTTIN)
            if time.monotonic() - start > AT_ONCE_S:
                return False
            tell({pid}, signal.SIGTERM)
        del self.asking[pid]
        tell({pid}, signal.SIGCONT)
        return False

    def lend(self, pid: int, name: str = "") -> None:
        """
        Args:
            pid: a worker. When a program of it was stopped as it began to read, its
                question stands on the terminal already, maybe above another one.
            name: whose question it is, to say so in that case.
        """
        is_open = self.asking.pop(pid, None) == signal.SIGTTIN
        is_here = self._in_front() in {os.getpgrp(), *self._lent}
        self.holder = pid
        self._lent.add(pid)
        with suppress(OSError):
            if is_open and name:
                os.write(self._tty, IS_OPEN.format(name).encode())
            if is_here:
                os.tcsetpgrp(self._tty, pid)
            os.killpg(pid, signal.SIGCONT)

    def take_back(self) -> None:
        """Sets the echo back too, as a program may have seen it off for another one."""
        if self._tty is not None and self.holder is not None:
            with suppress(OSError):
                if self._in_front() in self._lent:
                    os.tcsetpgrp(self._tty, os.getpgrp())
            self.holder = None
            self._set(self._before)

    def take_back_from(self, pid: int) -> None:
        if self.holder == pid:
            self.take_back()

    def withdraw(self) -> None:
        """Takes the terminal from a worker that asks no more, later each time."""
        now, pid = time.monotonic(), self.holder
        if pid is None or not self.asking or now < self._until:
            return
        is_set = self._attributes() != self._before
        if self._in_front() != pid or is_set or may_read(pid):
            self._until = now + AGAIN_S
            return
        self._patience *= 2
        self._until = now + self._patience
        with suppress(OSError):
            os.tcsetpgrp(self._tty, os.getpgrp())
        if self._attributes() != self._before:
            self.lend(pid)
            return
        self.take_back()
        read_again(pid)
        time.sleep(AGAIN_S)
        self.listen()

    def _let_end(self, group: int, until: float) -> None:
        """
        Args:
            group: the programs of a worker that ends. One of them that asked sets
                the terminal back before, and this process has to come after it.
            until: when to wait no longer.
        """
        while is_alive(group) and time.monotonic() < until:
            time.sleep(0.01)

    def _in_front(self) -> int:
        try:
            return os.tcgetpgrp(self._tty)
        except OSError:
            return 0

    def _attributes(self) -> list[Any]:
        """
        Returns:
            How the terminal is set, as it was at the start when it is gone.
        """
        try:
            return termios.tcgetattr(self._tty)
        except termios.error:
            return [*self._before]

    def _set(self, attributes: list[Any]) -> None:
        """
        Args:
            attributes: how to set the terminal, unless somebody else has it.
        """
        if self._in_front() == os.getpgrp():
            with suppress(OSError, termios.error):
                termios.tcsetattr(self._tty, termios.TCSADRAIN, attributes)

    def _pass_on(self, number: int, _frame: object) -> None:
        """
        Args:
            number: one of PASSED_ON, which ends or stops this process. The workers
                do not get it from the terminal, as each has a group of its own.
        """
        if number == signal.SIGTSTP:
            self.listen()
            tell(self._groups, signal.SIGSTOP)
        else:
            self._is_ending = True
            tell(self._groups, number)
            until = time.monotonic() + SET_BACK_S
            for group in self._groups:
                self.lend(group)
                self._let_end(group, until)
        now, holder = self._attributes(), self.holder
        self.take_back()
        signal.signal(number, signal.SIG_DFL)
        os.kill(os.getpid(), number)
        signal.signal(number, self._pass_on)
        self._set(now)
        if holder is not None and self._in_front() == os.getpgrp():
            self.lend(holder)
        tell(self._groups - self.asking.keys(), signal.SIGCONT)
