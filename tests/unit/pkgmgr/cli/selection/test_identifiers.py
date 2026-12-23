from __future__ import annotations

import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser
from tests.support.git_sandbox import isolated_root

COMMANDS_WITH_IDENTIFIERS = (
    ("add",),
    ("build",),
    ("changelog", "v1.0.0"),
    ("clone",),
    ("code",),
    ("deinstall",),
    ("delete",),
    ("explore",),
    ("install",),
    ("list",),
    ("make", "install", "--preview"),
    ("mirror", "list"),
    ("path",),
    ("publish",),
    ("pull",),
    ("push",),
    ("release", "patch"),
    ("status",),
    ("terminal",),
    ("up",),
    ("update",),
    ("version",),
    ("version", "--json"),
    ("workspace", "open"),
)


class IdentifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.base = os.path.join(self.root, "base")
        self.tool = {
            "provider": "github.com",
            "account": "acme",
            "repository": "tool",
        }
        os.makedirs(os.path.join(self.base, "github.com", "acme", "tool"))
        self.ctx = CLIContext(
            config_merged={"repositories": [self.tool]},
            repositories_base_dir=self.base,
            all_repositories=[self.tool],
            binaries_dir=os.path.join(self.root, "bin"),
            user_config_path=os.path.join(self.root, "config.yaml"),
        )

    def _run(self, *argv: str) -> tuple[int, str, str]:
        args = create_parser("pkgmgr").parse_args(list(argv))
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(err):
            try:
                dispatch_command(args, self.ctx)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_a_mistyped_repository_stops_every_command_before_it_acts(self) -> None:
        for command in COMMANDS_WITH_IDENTIFIERS:
            with (
                self.subTest(command=command),
                patch("subprocess.Popen", side_effect=AssertionError("ran a program")),
                patch("builtins.input", side_effect=AssertionError("asked")),
            ):
                code, out, err = self._run(*command, "tool", "typo", "other-typo")

                self.assertEqual((code, out), (2, ""))
                self.assertIn("'typo'", err)
                self.assertIn("'other-typo'", err)

    def test_create_takes_a_repository_that_is_not_configured_yet(self) -> None:
        with patch("pkgmgr.cli.commands.repos.create_repo") as create:
            code, _, err = self._run("create", "github.com/acme/new", "--preview")

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(create.call_args.args[0], "github.com/acme/new")

    def test_config_show_finds_a_repository_of_the_default_configs(self) -> None:
        code, out, err = self._run("config", "show", "tool")

        self.assertEqual((code, err), (0, ""))
        self.assertIn("github.com/acme/tool", out)

    def test_config_show_prints_no_password_of_an_address(self) -> None:
        self.tool["mirrors"] = {"backup": "https://me:hunter2@a.test/tool.git"}
        with open(self.ctx.user_config_path, "w", encoding="utf-8") as fh:
            json.dump(self.ctx.config_merged, fh)
        for selection in ("tool", "--all"):
            with self.subTest(selection=selection):
                code, out, _ = self._run("config", "show", selection)

                self.assertEqual(code, 0)
                self.assertIn("a.test/tool.git", out)
                self.assertNotIn("hunter2", out)

    def test_config_show_refuses_a_mistyped_repository(self) -> None:
        self.assertEqual(self._run("config", "show", "typo")[0], 2)


if __name__ == "__main__":
    unittest.main()
