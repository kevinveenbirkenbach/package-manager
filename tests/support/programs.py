from __future__ import annotations

import functools
import importlib
import os
import shutil
import signal
import tempfile
import time
import unittest
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from typing import Any, TypeVar
from unittest.mock import patch

CALL_END = "\x1e"
TRIES = 200
PAUSE_S = 0.05
Test = TypeVar("Test", bound=Callable)

needs_normal_user = unittest.skipIf(
    os.geteuid() == 0, "root passes every permission check, run it as a normal user"
)


def give_away(case: unittest.TestCase, folder: str | Path) -> None:
    """
    Args:
        case: the test whose cleanups restore who runs it.
        folder: a folder of the user that belongs to somebody else afterwards. Only
            root can hand it over, so another user becomes somebody else instead.
    """
    if os.geteuid() == 0:
        os.chown(folder, 12345, 12345)
        return
    caller = patch.object(os, "geteuid", return_value=os.geteuid() + 1)
    caller.start()
    case.addCleanup(caller.stop)


def fake_programs(
    case: unittest.TestCase, scripts: dict[str, str]
) -> Callable[[], list[list[str]]]:
    """
    Args:
        case: the test whose cleanups remove the programs and restore PATH.
        scripts: the shell code of each program by its name. PATH holds no
            other program.

    Returns:
        A function that reads the calls so far, each a program with its
        arguments. A program writes its call at once, so several of them can run
        at the same time.
    """
    scratch = tempfile.TemporaryDirectory()
    case.addCleanup(scratch.cleanup)
    calls = Path(scratch.name, "calls")
    calls.touch()
    programs = Path(scratch.name, "bin")
    programs.mkdir()
    for name, script in scripts.items():
        program = programs / name
        program.write_text(
            "#!/bin/sh\n"
            f"printf '%s\\0' {name} \"$@\" '{CALL_END}' >> '{calls}'\n"
            f"{script}\n",
            encoding="utf-8",
        )
        program.chmod(0o700)
    path = patch.dict(os.environ, {"PATH": str(programs)})
    path.start()
    case.addCleanup(path.stop)
    return lambda: [
        call.split("\0")[:-1]
        for call in calls.read_text(encoding="utf-8").split(f"{CALL_END}\0")[:-1]
    ]


def needs_programs(*names: str) -> Callable[[Test], Test]:
    """
    Args:
        names: the programs that the test starts.

    Returns:
        A decorator for a test or a test class. It fails what it decorates when
        a program is missing, because a skip would leave the run green.
    """
    return _needs([name for name in names if shutil.which(name) is None])


def _needs(missing: list[str]) -> Callable[[Test], Test]:
    def decorate(test: Test) -> Test:
        def fail(*_args: object, **_kwargs: object) -> None:
            names = ", ".join(missing)
            raise AssertionError(
                f"not installed: {names} (see the shell tests in flake.nix)"
            )

        if not missing:
            return test
        if isinstance(test, type):
            test.setUpClass = classmethod(fail)
            return test
        return functools.wraps(test)(fail)

    return decorate


def patch_in(module: str, name: str, **options: Any) -> Any:
    """
    Args:
        module: the full name of a module that its package hides behind a
            function of the same name, such as pkgmgr.core.git.run. Up to Python
            3.10 a patch by its path reaches the function instead.
        name: what to replace in it.
        options: the arguments of unittest.mock.patch.object.

    Returns:
        The patcher.
    """
    return patch.object(importlib.import_module(module), name, **options)


def heed_ctrl_c(case: unittest.TestCase) -> None:
    """
    Args:
        case: the test in which Ctrl-C raises KeyboardInterrupt, also when what
            started the tests ignores it.
    """
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    case.addCleanup(signal.signal, signal.SIGINT, before)


def _press(pid_file: Path, times: int) -> None:
    for _try in range(TRIES):
        if pid_file.exists() and pid_file.read_text():
            break
        time.sleep(PAUSE_S)
    for _time in range(times):
        os.kill(os.getpid(), signal.SIGINT)
        time.sleep(PAUSE_S * 10)


@contextmanager
def pressed(case: unittest.TestCase, pid_file: Path, times: int) -> Iterator[None]:
    """
    Args:
        case: the test, which expects the interruption.
        pid_file: gets the numbers of the programs that are started inside, and
            Ctrl-C comes once they are there.
        times: how often it is pressed.
    """
    pid_file.unlink(missing_ok=True)
    user = Thread(target=_press, args=(pid_file, times))
    user.start()
    with case.assertRaises(KeyboardInterrupt):
        try:
            yield
        finally:
            while user.is_alive():
                user.join(PAUSE_S)


def all_gone(pid_file: Path) -> bool:
    """
    Args:
        pid_file: holds the numbers of some programs.

    Returns:
        Whether every one of them has ended, soon at the latest.
    """
    stats = [Path("/proc", pid, "stat") for pid in pid_file.read_text().split()]
    for _try in range(TRIES):
        if not any(stat.exists() and ") Z " not in stat.read_text() for stat in stats):
            return True
        time.sleep(PAUSE_S)
    return False
