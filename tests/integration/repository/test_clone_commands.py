from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from tests.support.cli import context_of, run_cli
from tests.support.git_sandbox import AUTHOR, git, isolated_root


class CloneCommandTests(unittest.TestCase):
    """
    No git command leaves the machine: each kind of clone address leads to a
    directory of its own, and an address outside them does not answer.
    """

    def setUp(self) -> None:
        env = {**AUTHOR, "GIT_SSH_COMMAND": "false", "GIT_ALLOW_PROTOCOL": "file:ssh"}
        self.root = Path(isolated_root(self, env))
        self.base = self.root / "base"
        for name, address in (
            ("ssh", "git@github.com:"),
            ("https", "https://github.com/"),
            ("port", "ssh://git@github.com:2222/"),
        ):
            rewrite = f"url.file://{self.root}/{name}/.insteadOf"
            git(str(self.root), "config", "--global", rewrite, address)
        self.repos: list[dict[str, Any]] = []
        self.proj = self._entry("proj")

    def _entry(self, name: str, **settings: Any) -> dict[str, Any]:
        entry = {
            "provider": "github.com",
            "account": "me",
            "repository": name,
            **settings,
        }
        self.repos.append(entry)
        return entry

    def _serve(self, kind: str) -> None:
        self._serve_named(kind, "proj")

    def _serve_named(self, kind: str, name: str) -> None:
        remote = self.root / kind / "me" / f"{name}.git"
        work = self.root / "work" / kind / name
        git(str(self.root), "init", "-b", "main", str(work))
        for number in (1, 2):
            git(str(work), "commit", "--allow-empty", "-m", f"commit {number}")
        git(str(self.root), "clone", "--bare", str(work), str(remote))

    def _checkout(self) -> Path:
        return self.base / "github.com" / "me" / "proj"

    def _run(self, *argv: str, typed: str = "") -> tuple[int, str, str]:
        return run_cli(list(argv), context_of(self.repos, self.base, self.root), typed)

    def test_a_clone_that_fails_fails_the_command_after_the_others(self) -> None:
        self._entry("two")
        self._serve_named("https", "two")

        code, out, _ = self._run("clone", "--clone-mode", "https", "proj", "two")

        self.assertEqual(code, 1)
        self.assertIn("clone failed for 'proj'", out)
        self.assertTrue((self._checkout().with_name("two") / ".git").is_dir())

    def test_https_replaces_ssh_only_after_a_yes(self) -> None:
        self._serve("https")

        for typed in ("", "n\n"):
            with self.subTest(typed=typed):
                self.assertEqual(self._run("clone", "proj", typed=typed)[0], 1)
                self.assertFalse(self._checkout().exists())
        self.assertEqual(self._run("clone", "proj", typed="y\n")[0], 0)
        self.assertTrue((self._checkout() / ".git").is_dir())

    def test_the_port_of_the_entry_is_part_of_the_address(self) -> None:
        self.proj["port"] = 2222
        self._serve("port")

        self.assertEqual(self._run("clone", "proj")[0], 0)

    def test_more_arguments_reach_git(self) -> None:
        self._serve("ssh")

        self.assertEqual(self._run("clone", "proj", "-a", "--depth", "1")[0], 0)

        count = git(str(self._checkout()), "rev-list", "--count", "HEAD")
        self.assertEqual(count, "1")

    def test_a_preview_of_a_pinned_repository_only_shows_the_clone(self) -> None:
        self.proj["verified"] = {"commit": "0" * 40}

        code, out, _ = self._run("clone", "proj", "--preview")

        self.assertEqual(code, 0)
        self.assertIn("git@github.com:me/proj.git", out)
        self.assertFalse(self.base.exists())

    def test_a_clone_that_is_not_what_the_config_pins_needs_a_yes(self) -> None:
        self.proj["verified"] = {"commit": "0" * 40}
        self._serve("ssh")

        for typed in ("", "n\n"):
            with self.subTest(typed=typed):
                code, _, err = self._run("clone", "proj", typed=typed)

                self.assertEqual(code, 1)
                self.assertIn("pkgmgr clone --no-verification proj", err)
                self.assertEqual(list(self._checkout().parent.iterdir()), [])
        self.assertEqual(self._run("clone", "proj", typed="y\n")[0], 0)
        self.assertEqual(
            list(self._checkout().parent.iterdir()),
            [self._checkout()],
        )

    def test_an_installation_asks_once_about_its_fresh_clone(self) -> None:
        self.proj["verified"] = {"commit": "0" * 40}
        self._serve("ssh")

        for typed, code in (("n\n", 1), ("y\n", 0)):
            with self.subTest(typed=typed):
                answer = self._run("install", "proj", typed=typed)

                self.assertEqual(answer[0], code, answer)
                self.assertEqual(answer[1].count("[y/N]"), 1)
                self.assertEqual(self._checkout().is_dir(), code == 0)

    def test_a_command_of_an_older_checkout_never_starts_a_refused_clone(
        self,
    ) -> None:
        self.proj["verified"] = {"commit": "0" * 40}
        self._serve("ssh")
        command = self.root / "bin" / "proj"
        command.parent.mkdir()
        command.symlink_to(self._checkout() / ".git" / "HEAD")
        while_asked = []

        def answer(_question: str) -> str:
            while_asked.append(command.exists())
            return "n"

        for argv, code in (
            (("clone", "proj"), 1),
            (("install", "proj"), 1),
            (("update", "proj"), 1),
            (("install", "proj", "--silent"), 0),
            (("update", "proj", "--silent"), 0),
        ):
            with self.subTest(argv=argv), patch("builtins.input", answer):
                self.assertEqual(self._run(*argv)[0], code)
                self.assertFalse(command.exists())
        self.assertEqual(while_asked, [False] * 3)

    def test_a_repository_that_is_there_already_is_fine(self) -> None:
        self._serve("ssh")
        self._run("clone", "proj")

        code, out, _ = self._run("clone", "proj")

        self.assertEqual(code, 0)
        self.assertIn("already exists", out)

    def test_an_entry_without_an_address_fails(self) -> None:
        nameless = {"repository": "proj", "directory": str(self.root / "elsewhere")}
        self.repos[:] = [nameless]

        code, _, err = self._run("clone", "proj")

        self.assertEqual(code, 1)
        self.assertIn("proj", err)

    def test_a_named_repository_without_a_checkout_fails(self) -> None:
        self._serve_named("ssh", "two")
        self._entry("two")
        self._run("clone", "two")

        for command in ("pull", "push", "status", "diff"):
            with self.subTest(command=command):
                code, _, err = self._run(command, "proj")

                self.assertEqual(code, 1)
                self.assertIn(str(self._checkout()), err)
        self.assertEqual(self._run("status", "--all")[0], 0)
        self.assertEqual(self._run("pull", "--all")[0], 0)

    def test_publish_and_changelog_fail_for_a_named_one_without_a_checkout(
        self,
    ) -> None:
        for command in (("publish",), ("changelog", "v1.0.0")):
            with self.subTest(command=command[0]):
                self.assertEqual(self._run(*command, "proj")[0], 1)
                self.assertEqual(self._run(*command, "--all")[0], 0)

    def test_the_directory_setting_says_where_a_repository_lives(self) -> None:
        self.proj["directory"] = "~/work/proj"
        self._serve("ssh")

        self.assertEqual(self._run("clone", "proj")[0], 0)
        self.assertEqual(self._run("pull", "proj")[0], 0)
        self.assertEqual(self._run("status", "proj")[0], 0)

        self.assertTrue((self.root / "home" / "work" / "proj" / ".git").is_dir())
        self.assertFalse(self.base.exists())

    def test_a_relative_directory_counts_from_the_current_one(self) -> None:
        self.proj["directory"] = "work/proj"
        self._serve("ssh")

        self.assertEqual(self._run("clone", "proj")[0], 0)

        self.assertTrue((self.root / "work" / "proj" / ".git").is_dir())
        self.assertEqual(self._run("status", "proj")[0], 0)

    def test_a_silent_run_does_not_ask_whether_https_replaces_ssh(self) -> None:
        self._serve("https")

        for command in ("install", "update"):
            with self.subTest(command=command):
                code, out, _ = self._run(command, "proj", "--silent", typed="y\n")

                self.assertEqual(code, 0)
                self.assertNotIn("[y/N]", out)
                self.assertIn("Cloning failed for repository proj", out)
                self.assertFalse(self._checkout().exists())


if __name__ == "__main__":
    unittest.main()
