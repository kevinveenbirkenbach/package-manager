from __future__ import annotations

import os
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch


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
