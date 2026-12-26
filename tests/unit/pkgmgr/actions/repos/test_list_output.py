from __future__ import annotations

import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.list import list_repositories
from tests.support.cli import Terminal, repositories_of

SOURCES = Path(__file__).resolve().parents[5] / "src"
MANY = """
from pkgmgr.actions.repository.list import list_repositories
from tests.support.cli import repositories_of

names = [f"tool-{number}" for number in range(5000)]
list_repositories(repositories_of("alice", *names), "/none", "/none")
"""


class ListOutputTests(unittest.TestCase):
    def _printed(self, out: io.StringIO, **environ: str) -> str:
        entry = {**repositories_of("alice", "demo")[0], "alias": "dm", "ignore": True}
        with (
            patch.dict(os.environ, environ),
            redirect_stdout(out),
        ):
            if not environ:
                os.environ.pop("NO_COLOR", None)
            list_repositories([entry], "/none", "/none", show_description=True)
        return out.getvalue()

    def test_only_a_terminal_gets_colours(self) -> None:
        plain = self._printed(io.StringIO())

        self.assertNotIn("\x1b", plain)
        self.assertIn("absent,alias-missing,ignored", plain)
        self.assertIn("\x1b[", self._printed(Terminal()))

    def test_no_color_holds_for_a_terminal_too(self) -> None:
        self.assertEqual(
            self._printed(Terminal(), NO_COLOR="1"), self._printed(io.StringIO())
        )
        self.assertIn("\x1b[", self._printed(Terminal(), NO_COLOR=""))

    def test_a_reader_that_stops_early_ends_the_list_quietly(self) -> None:
        paths = os.pathsep.join([str(SOURCES), str(SOURCES.parent)])
        with subprocess.Popen(
            [sys.executable, "-c", MANY],
            env={**os.environ, "PYTHONPATH": paths},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as process:
            first = process.stdout.readline()
            process.stdout.close()
            said = process.stderr.read()

        self.assertIn("IDENTIFIER", first)
        self.assertEqual((process.returncode, said), (0, ""))


if __name__ == "__main__":
    unittest.main()
