from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pkgmgr.cli.context import CLIContext
from tests.support.cli import run_cli
from tests.support.git_sandbox import isolated_root

COMMANDS = (
    ("add",),
    ("build",),
    ("changelog", "v1.0.0"),
    ("checkout",),
    ("clone",),
    ("code",),
    ("commit",),
    ("deinstall",),
    ("down",),
    ("exec",),
    ("explore",),
    ("install",),
    ("make", "deinstall"),
    ("make", "install"),
    ("mirror", "merge", "config", "file"),
    ("mirror", "provision"),
    ("mirror", "setup"),
    ("mirror", "visibility", "public"),
    ("path",),
    ("publish",),
    ("pull",),
    ("push",),
    ("rebase",),
    ("release", "patch"),
    ("reset",),
    ("restart",),
    ("revert",),
    ("shell",),
    ("start",),
    ("status",),
    ("stop",),
    ("terminal",),
    ("up",),
    ("update",),
    ("version",),
    ("workspace", "open"),
)


class ListOptionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.base = os.path.join(self.root, "base")
        self.repos = [self._entry("tool"), self._entry("other")]
        os.makedirs(os.path.join(self.base, "github.com", "acme", "tool"))

    def _entry(self, name: str) -> dict[str, str]:
        return {"provider": "github.com", "account": "acme", "repository": name}

    def _run(self, *argv: str) -> tuple[int, str, str]:
        ctx = CLIContext(
            config_merged={"repositories": self.repos},
            repositories_base_dir=self.base,
            all_repositories=self.repos,
            binaries_dir=os.path.join(self.root, "bin"),
            user_config_path=os.path.join(self.root, "config.yaml"),
        )
        return run_cli(list(argv), ctx)

    def test_every_command_names_the_repositories_and_does_nothing(self) -> None:
        for command in COMMANDS:
            with (
                self.subTest(command=command),
                patch("subprocess.Popen", side_effect=AssertionError("ran a program")),
                patch("builtins.input", side_effect=AssertionError("asked")),
            ):
                code, out, _ = self._run(*command, "tool", "--list")

                self.assertEqual(code, 0)
                self.assertIn("tool", out)
                self.assertNotIn("other", out)

    def test_the_directories_are_shown(self) -> None:
        self.repos[1]["directory"] = os.path.join(self.root, "elsewhere")

        _, out, _ = self._run("pull", "--all", "--list")

        self.assertIn(os.path.join(self.base, "github.com", "acme", "tool"), out)
        self.assertIn(os.path.join(self.root, "elsewhere"), out)


class ListCommandTests(ListOptionTests):
    def test_without_a_selection_it_lists_every_repository(self) -> None:
        code, out, _ = self._run("list")

        self.assertEqual(code, 0)
        self.assertIn("tool", out)
        self.assertIn("other", out)

    def test_filters_and_names_still_narrow_it(self) -> None:
        for argv in (("list", "tool"), ("list", "--status", "present")):
            with self.subTest(argv=argv):
                _, out, _ = self._run(*argv)

                self.assertIn("tool", out)
                self.assertNotIn("other", out)


if __name__ == "__main__":
    unittest.main()
