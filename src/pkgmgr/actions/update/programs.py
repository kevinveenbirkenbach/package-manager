from __future__ import annotations

import os
import signal
from contextlib import suppress
from pathlib import Path

READ = ("0", "3", "63")


def tell(groups: set[int], number: int) -> None:
    for group in groups:
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(group, number)


def programs(group: int) -> list[Path]:
    """
    Args:
        group: a process group.

    Returns:
        The folder in /proc of each of its programs. One that has ended stays in its
        group until somebody collects it, which nobody does in a container without
        an init, so those do not count.
    """
    found = []
    for program in Path("/proc").glob("[0-9]*"):
        with suppress(OSError):
            told = (program / "stat").read_text().rpartition(")")[2].split()
            if int(told[2]) == group and told[0] != "Z":
                found.append(program)
    return found


def may_read(group: int) -> bool:
    """
    Args:
        group: the programs of a worker.

    Returns:
        Whether one of them waits for what somebody types, as far as Linux tells it.
        READ has the number of that call on each kind of processor. One of another
        user, as below sudo, may do so, and nothing here can stop it.
    """
    for program in programs(group):
        try:
            os.kill(int(program.name), 0)
        except PermissionError:
            return True
        except ProcessLookupError:
            continue
        with suppress(OSError, ValueError):
            call, place = (program / "syscall").read_text().split()[:2]
            file = os.readlink(program / "fd" / f"{int(place, 16)}")
            if call in READ and file.startswith(("/dev/tty", "/dev/pts/")):
                return True
    return False


def read_again(group: int) -> None:
    """
    Args:
        group: the programs of a worker in the background. One that began to read
            while it had the terminal still gets the next line. After this stop it
            starts again, which the system answers as for the others there.
    """
    tell({group}, signal.SIGSTOP)
    tell({group}, signal.SIGCONT)


def is_alive(group: int) -> bool:
    """
    Args:
        group: the programs of a worker that ends.

    Returns:
        Whether one of them still runs.
    """
    try:
        os.killpg(group, 0)
    except OSError:
        return False
    return bool(programs(group)) or not Path("/proc/self/stat").exists()
