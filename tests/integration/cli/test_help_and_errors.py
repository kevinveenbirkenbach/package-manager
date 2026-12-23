from __future__ import annotations

import argparse
import os
import unittest
from collections.abc import Iterator
from unittest.mock import patch

from pkgmgr.cli.parser import create_parser
from tests.support.cli import CheckoutCase


def _commands(parser: argparse.ArgumentParser) -> Iterator[list[str]]:
    """
    Args:
        parser: the parser of pkgmgr or of one of its commands.

    Yields:
        The words of every command and subcommand below it.
    """
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, command in action.choices.items():
                yield [name]
                yield from ([name, *words] for words in _commands(command))


class HelpAndErrorTests(CheckoutCase):
    def test_every_command_and_subcommand_prints_its_help(self) -> None:
        commands = list(_commands(create_parser("pkgmgr")))
        self.assertIn(["branch", "cleanup"], commands)
        for words in commands:
            with self.subTest(command=" ".join(words)):
                code, out, err = self._run(*words, "--help")

                self.assertEqual((code, err), (0, ""))
                self.assertIn(f"usage: pkgmgr {' '.join(words)}", out)

    def test_an_error_goes_to_stderr_and_names_the_next_step(self) -> None:
        nowhere = os.path.join(self.root, "nowhere")
        for argv, code, step in (
            (["status", "nobody"], 2, "pkgmgr list --all"),
            (["make", "install", "demo"], 127, "'make'"),
        ):
            with (
                self.subTest(argv=" ".join(argv)),
                patch.dict(os.environ, {"PATH": nowhere}),
            ):
                exited, _out, err = self._run(*argv)

                self.assertEqual(exited, code)
                self.assertIn(step, err)

    def test_a_repository_that_is_not_cloned_is_named_on_stderr(self) -> None:
        os.rmdir(self.checkout)
        for argv in (["status"], ["make", "install"], ["pull"], ["push"]):
            with self.subTest(argv=" ".join(argv)):
                code, out, err = self._run(*argv, "demo")

                self.assertEqual((code, out), (1, ""))
                self.assertIn("pkgmgr clone demo", err)


if __name__ == "__main__":
    unittest.main()
