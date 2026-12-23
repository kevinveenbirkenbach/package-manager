from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from tests.support.cli import context_of, repositories_of, run_cli
from tests.support.git_sandbox import isolated_root


class ReposCommandCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.repos = repositories_of("acme", "one", "two")

    def _path(self, name: str) -> str:
        return os.path.join(self.root, "github.com", "acme", name)

    def _run(self, *argv: str) -> tuple[int, str, str]:
        return run_cli([*argv], context_of(self.repos, self.root, self.root))


class PathTests(ReposCommandCase):
    def test_path_lies_below_the_base_directory_unless_the_entry_names_one(self):
        self.repos[1]["directory"] = "~/work/two"

        code, out, _ = self._run("path", "one", "two")

        home = os.path.join(self.root, "home", "work", "two")
        self.assertEqual((code, out.splitlines()), (0, [self._path("one"), home]))


class ShellTests(ReposCommandCase):
    def test_shell_runs_in_the_directory_of_each_repository(self):
        for name in ("one", "two"):
            os.makedirs(self._path(name))

        code, _, _ = self._run("shell", "one", "two", "-c", "touch", "ran")

        self.assertEqual(code, 0)
        for name in ("one", "two"):
            self.assertTrue(os.path.exists(os.path.join(self._path(name), "ran")))

    def test_shell_in_a_missing_directory_fails_and_runs_nothing(self):
        os.makedirs(self._path("two"))

        code, out, err = self._run("shell", "one", "two", "-c", "touch", "ran")

        self.assertEqual((code, out), (1, ""))
        self.assertIn(self._path("one"), err)
        self.assertEqual(os.listdir(self._path("two")), [])

    def test_shell_without_a_command_is_a_usage_error(self):
        code, out, err = self._run("shell", "one")

        self.assertEqual((code, out), (2, ""))
        self.assertIn("-c", err)


class EmptySelectionTests(ReposCommandCase):
    def test_outside_every_repository_nothing_is_done(self):
        for command in ("deinstall", "delete", "path", "shell -c true"):
            with self.subTest(command=command):
                code, out, err = self._run(*command.split())

                self.assertEqual(out, "")
                self.assertIn(self.root, err)
                self.assertEqual(code, int(command.startswith(("path", "shell"))))

    def test_a_filter_that_matches_nothing_fails(self):
        for command in ("install", "deinstall", "delete", "path", "shell"):
            with self.subTest(command=command):
                words = ["-c", "true"] if command == "shell" else []

                code, out, err = self._run(command, "--string", "nope", *words)

                self.assertEqual((code, out), (1, ""))
                self.assertIn("the selection", err)

    def test_an_unknown_name_fails_before_anything_happens(self):
        own = ("install", "deinstall", "delete", "path")
        passed_on = ("status", "pull", "push", "clone", "up")
        for command in (*own, *passed_on):
            with self.subTest(command=command):
                code, out, err = self._run(command, "nope")

                self.assertEqual((code, out), (2, ""))
                self.assertIn("nope", err)

    def test_the_setup_scripts_can_install_outside_every_repository(self):
        with patch("pkgmgr.cli.commands.repos.install_repos") as install:
            code, _, err = self._run("install")

        self.assertEqual(code, 0)
        self.assertIn(self.root, err)
        install.assert_not_called()


if __name__ == "__main__":
    unittest.main()
