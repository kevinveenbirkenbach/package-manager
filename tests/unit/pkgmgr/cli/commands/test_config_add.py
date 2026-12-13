from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import yaml

from pkgmgr.actions.config.add import config_add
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

    def test_command_flag_keeps_the_config_command_dispatch(self):
        args = _parse([*FULL_FLAGS, "--command", "tool-cli"])

        self.assertEqual((args.command, args.subcommand), ("config", "add"))


if __name__ == "__main__":
    unittest.main()
