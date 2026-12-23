from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.repository.configure import DECLARATION_PATH
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser


class ConfigureCase(unittest.TestCase):
    """
    Attributes:
        repo: Directory of a repository that _declare() writes to.
        user_config: Path of the user's own config; no file until a test
            writes one.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.user_config = self.repo / "user" / "config.yaml"
        self.user_config.parent.mkdir()
        gh = patch("subprocess.run", side_effect=AssertionError("no gh call"))
        gh.start()
        self.addCleanup(gh.stop)

    def _declare(self, text: str) -> None:
        path = self.repo / DECLARATION_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _run(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(err):
            try:
                args = create_parser("pkgmgr").parse_args(list(argv))
                ctx = SimpleNamespace(
                    all_repositories=[], user_config_path=str(self.user_config)
                )
                dispatch_command(args, ctx)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()
