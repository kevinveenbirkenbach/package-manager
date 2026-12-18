from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

from pkgmgr.actions.repository.configure import DECLARATION_PATH
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser


class TestRepoConfigureCli(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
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
                dispatch_command(args, SimpleNamespace(all_repositories=[]))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_mode_is_required(self) -> None:
        code, _, _ = self._run("repo", "configure", str(self.repo))
        self.assertEqual(code, 2)

    def test_modes_are_mutually_exclusive(self) -> None:
        code, _, _ = self._run(
            "repo", "configure", str(self.repo), "--check", "--apply"
        )
        self.assertEqual(code, 2)

    def test_unconfigured_repository_exits_zero_in_every_mode(self) -> None:
        for mode in ("--check", "--dry-run", "--apply"):
            with self.subTest(mode):
                code, out, _ = self._run("repo", "configure", str(self.repo), mode)
                self.assertEqual(code, 0)
                self.assertTrue(out.rstrip().endswith("not configured"))

    def test_invalid_declaration_exits_two_naming_the_key(self) -> None:
        self._declare("secrets:\n  - name: A\n    source: stdin\n    value: x\n")
        code, _, err = self._run("repo", "configure", str(self.repo), "--check")
        self.assertEqual(code, 2)
        self.assertIn("secrets[0].value", err)

    def test_dry_run_prints_the_merged_declaration(self) -> None:
        self._declare("extends: [scorecard]\nrepository:\n  has_wiki: false\n")
        code, out, _ = self._run("repo", "configure", str(self.repo), "--dry-run")
        self.assertEqual(code, 0)
        printed = yaml.safe_load(out)
        self.assertEqual(printed["repository"], {"has_wiki": False})
        self.assertTrue(printed["branches"][0]["default"])


if __name__ == "__main__":
    unittest.main()
