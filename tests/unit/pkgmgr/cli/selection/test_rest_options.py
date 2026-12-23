from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr

from pkgmgr.cli.parser import create_parser


class RestOptionTests(unittest.TestCase):
    def _parse(self, *argv: str):
        return create_parser("pkgmgr").parse_args(list(argv))

    def test_everything_behind_args_is_passed_on_as_typed(self) -> None:
        for command in (("checkout",), ("make", "install"), ("mirror", "list")):
            for option in ("-a", "--args"):
                with self.subTest(command=command, option=option):
                    args = self._parse(
                        *command, "tool", option, "main", "--", "file", "--all"
                    )

                    self.assertEqual(args.identifiers, ["tool"])
                    self.assertEqual(args.extra_args, ["main", "--", "file", "--all"])
                    self.assertFalse(args.all)

    def test_a_shell_command_keeps_its_own_options(self) -> None:
        args = self._parse("shell", "tool", "-c", "git", "log", "-a", "--", "file")

        self.assertEqual(args.identifiers, ["tool"])
        self.assertEqual(args.shell_command, ["git", "log", "-a", "--", "file"])
        self.assertEqual(args.extra_args, [])

    def test_make_takes_nothing_before_its_subcommand(self) -> None:
        for word in ("--preview", "--all", "tool"):
            with (
                self.subTest(word=word),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as raised,
            ):
                self._parse("make", word, "install")

            self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
