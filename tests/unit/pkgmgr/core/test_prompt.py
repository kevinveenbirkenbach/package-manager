from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import pkgmgr.cli
from pkgmgr.core.prompt import ask, confirmed
from tests.support.git_sandbox import git, isolated_root


class PromptTests(unittest.TestCase):
    def _typed(self, text: str):
        return patch("sys.stdin", io.StringIO(text))

    def test_only_y_and_yes_confirm(self) -> None:
        for typed, wanted in (
            ("y\n", True),
            (" YES \n", True),
            ("\n", False),
            ("n\n", False),
            ("yep\n", False),
        ):
            with (
                self.subTest(typed=typed),
                self._typed(typed),
                redirect_stdout(io.StringIO()),
            ):
                self.assertIs(confirmed("Go on?"), wanted)

    def test_a_closed_input_is_a_no_that_is_explained(self) -> None:
        out = io.StringIO()

        with self._typed(""), redirect_stdout(out):
            self.assertIs(confirmed("Go on?"), False)

        self.assertIn("Go on?", out.getvalue())
        self.assertIn("input is closed", out.getvalue())

    def test_a_question_that_needs_an_answer_names_itself(self) -> None:
        with (
            self._typed(""),
            redirect_stdout(io.StringIO()),
            self.assertRaises(EOFError) as raised,
        ):
            ask("Which one? ")

        self.assertIn("Which one?", str(raised.exception))


class ClosedInputTests(unittest.TestCase):
    def test_deleting_without_a_terminal_deletes_nothing_and_fails(self) -> None:
        root = isolated_root(self, {})
        checkout = os.path.join(root, "github.com", "acme", "tool")
        git(root, "init", checkout)
        entry = {"provider": "github.com", "account": "acme", "repository": "tool"}
        config = {"repositories": [entry], "directories": {"repositories": root}}
        err = io.StringIO()

        with (
            patch("pkgmgr.cli.load_config", return_value=config),
            patch("sys.argv", ["pkgmgr", "delete", "tool"]),
            patch("sys.stdin", io.StringIO("")),
            redirect_stdout(err),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            pkgmgr.cli.main()

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("input is closed", err.getvalue())
        self.assertTrue(os.path.isdir(checkout))


if __name__ == "__main__":
    unittest.main()
