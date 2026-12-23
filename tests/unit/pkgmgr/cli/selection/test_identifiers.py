from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from tests.support.cli import context_of, run_cli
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
        self.ctx = context_of([self.tool], self.base, self.root)

    def _run(self, *argv: str) -> tuple[int, str, str]:
        return run_cli(list(argv), self.ctx)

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
