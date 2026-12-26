from __future__ import annotations

import functools
import importlib
import importlib.util
import os
import shutil
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar
from unittest.mock import patch

Test = TypeVar("Test", bound=Callable)

needs_normal_user = unittest.skipIf(
    os.geteuid() == 0, "root passes every permission check, run it as a normal user"
)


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
        arguments.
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
            f"{{ printf '%s\\0' {name} \"$@\"; echo; }} >> '{calls}'\n"
            f"{script}\n",
            encoding="utf-8",
        )
        program.chmod(0o700)
    path = patch.dict(os.environ, {"PATH": str(programs)})
    path.start()
    case.addCleanup(path.stop)
    return lambda: [
        line.split("\0")[:-1] for line in calls.read_text(encoding="utf-8").splitlines()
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


def needs_module(name: str) -> Callable[[Test], Test]:
    """
    Args:
        name: the Python module that the test imports.

    Returns:
        The decorator of needs_programs, for a module.
    """
    return _needs([] if importlib.util.find_spec(name) else [name])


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
