from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import yaml

from pkgmgr.actions.config.add import config_add, interactive_add
from pkgmgr.cli.parser import create_parser

FULL_FLAGS = [
    "--provider",
    "github.com",
    "--account",
    "alice",
    "--repository",
    "tool",
]


def _parse(flags: list[str]):
    return create_parser("test parser").parse_args(["config", "add", *flags])


class ConfigAddTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "config.yaml")
        no_input = patch(
            "builtins.input", side_effect=AssertionError("input() must not run")
        )
        no_input.start()
        self.addCleanup(no_input.stop)

    def _add(self, flags: list[str]) -> None:
        with (
            patch("sys.stdin", io.StringIO()),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            config_add(_parse(flags), {}, self.path)

    def _repositories(self) -> list[dict]:
        with open(self.path) as f:
            return yaml.safe_load(f)["repositories"]

    def test_flags_write_the_entry_without_prompting(self):
        self._add([*FULL_FLAGS, "--command", "tool-cli", "--ignore"])

        self.assertEqual(
            self._repositories(),
            [
                {
                    "provider": "github.com",
                    "account": "alice",
                    "repository": "tool",
                    "command": "tool-cli",
                    "ignore": True,
                }
            ],
        )

    def test_partial_flags_exit_2_and_write_nothing(self):
        with self.assertRaises(SystemExit) as raised:
            self._add(["--provider", "github.com"])

        self.assertEqual(raised.exception.code, 2)
        self.assertFalse(os.path.exists(self.path))

    def test_no_flags_without_a_terminal_exit_2(self):
        with self.assertRaises(SystemExit) as raised:
            self._add([])

        self.assertEqual(raised.exception.code, 2)
        self.assertFalse(os.path.exists(self.path))

    def test_duplicate_entry_exits_1_and_keeps_the_file(self):
        self._add(FULL_FLAGS)
        with open(self.path, "rb") as f:
            before = f.read()

        with self.assertRaises(SystemExit) as raised:
            self._add([*FULL_FLAGS, "--description", "again"])

        self.assertEqual(raised.exception.code, 1)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_padded_identity_flags_count_as_duplicate(self):
        self._add(FULL_FLAGS)
        with open(self.path, "rb") as f:
            before = f.read()

        with self.assertRaises(SystemExit) as raised:
            self._add(
                [
                    "--provider",
                    " github.com ",
                    "--account",
                    " alice ",
                    "--repository",
                    " tool ",
                ]
            )

        self.assertEqual(raised.exception.code, 1)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_empty_required_flags_exit_2_even_in_a_terminal(self):
        tty = io.StringIO()
        tty.isatty = lambda: True
        with (
            patch("sys.stdin", tty),
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as raised,
        ):
            config_add(
                _parse(["--provider", "", "--account", "", "--repository", ""]),
                {},
                self.path,
            )

        self.assertEqual(raised.exception.code, 2)
        self.assertFalse(os.path.exists(self.path))

    def test_numeric_repository_in_the_file_counts_as_duplicate(self):
        with open(self.path, "w") as f:
            f.write(
                "repositories:\n"
                "- provider: github.com\n  account: alice\n  repository: 2048\n"
            )
        with open(self.path, "rb") as f:
            before = f.read()

        with self.assertRaises(SystemExit) as raised:
            self._add(
                [
                    "--provider",
                    "github.com",
                    "--account",
                    "alice",
                    "--repository",
                    "2048",
                ]
            )

        self.assertEqual(raised.exception.code, 1)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_command_flag_keeps_the_config_command_dispatch(self):
        args = _parse([*FULL_FLAGS, "--command", "tool-cli"])

        self.assertEqual((args.command, args.subcommand), ("config", "add"))

    def test_empty_optional_flags_are_kept_but_an_empty_command_is_auto_detected(
        self,
    ):
        self._add([*FULL_FLAGS, "--replacement", "", "--command", ""])

        entry = self._repositories()[0]
        self.assertEqual(entry["replacement"], "")
        self.assertNotIn("command", entry)

    def test_no_command_flag_writes_command_null(self):
        self._add([*FULL_FLAGS, "--no-command"])

        self.assertIsNone(self._repositories()[0]["command"])

    def test_command_and_no_command_together_exit_2_and_write_nothing(self):
        with self.assertRaises(SystemExit) as raised:
            self._add([*FULL_FLAGS, "--command", "tool-cli", "--no-command"])

        self.assertEqual(raised.exception.code, 2)
        self.assertFalse(os.path.exists(self.path))

    def _interactive(self, *command_answers: str) -> dict:
        answers = ["github.com", "alice", "tool", *command_answers]
        with (
            patch("builtins.input", side_effect=[*answers, "", "", "", "n", "y"]),
            redirect_stdout(io.StringIO()),
        ):
            interactive_add({}, self.path)
        return self._repositories()[0]

    def test_an_interactive_entry_without_a_yes_fails_and_writes_nothing(self):
        answers = ["github.com", "alice", "tool", "tool-cli", "", "", "", "n"]
        for last in ("n", "", EOFError()):
            with (
                self.subTest(last=repr(last)),
                patch("builtins.input", side_effect=[*answers, last]),
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as raised,
            ):
                interactive_add({}, self.path)

            self.assertEqual(raised.exception.code, 1)
            self.assertFalse(os.path.exists(self.path))

    def test_an_address_typed_as_a_name_is_neither_shown_nor_kept(self):
        out, err = io.StringIO(), io.StringIO()
        answers = ["https://me:t0ken@github.com", "alice", "tool", *[""] * 4, "n", "y"]
        with (
            patch("builtins.input", side_effect=answers),
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            interactive_add({}, self.path)

        self.assertEqual(raised.exception.code, 2)
        self.assertNotIn("t0ken", out.getvalue() + err.getvalue())
        self.assertFalse(os.path.exists(self.path))

    def test_an_input_that_ends_early_says_what_to_do(self):
        with (
            patch("builtins.input", side_effect=["github.com", EOFError()]),
            redirect_stdout(io.StringIO()),
            self.assertRaisesRegex(EOFError, "Account.*terminal"),
        ):
            interactive_add({}, self.path)

        self.assertFalse(os.path.exists(self.path))

    def test_interactive_blank_command_declared_absent_writes_null(self):
        self.assertIsNone(self._interactive("", "y")["command"])

    def test_interactive_blank_command_otherwise_stays_auto_detected(self):
        self.assertNotIn("command", self._interactive("", "n"))

    def test_interactive_typed_command_skips_the_no_command_question(self):
        self.assertEqual(self._interactive("tool-cli")["command"], "tool-cli")


if __name__ == "__main__":
    unittest.main()
