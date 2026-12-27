from __future__ import annotations

import os
import shutil
import unittest
from unittest.mock import patch

from tests.integration.cli.add._case import AddCase
from tests.support.git_sandbox import git

ADDRESS = "https://github.com/alice/mytool"
SPELLINGS = (
    ADDRESS,
    "https://GitHub.com/Alice/mytool",
    "https://github.com/alice/MyTool",
)
PINNED = """\
repositories:
  - provider: github.com
    account: alice
    repository: mytool
    verified:
      gpg_keys: ["0123456789ABCDEF"]
"""
QUESTION = "[y/N]"


class CloneAddressTests(AddCase):
    def _origin(self, name: str) -> str:
        return git(str(self._clone_of(name)), "config", "remote.origin.url")

    def test_clone_by_address_twice(self) -> None:
        self._serve("https", "alice/mytool")

        self.assertEqual(self._run("clone", ADDRESS)[0], 0)

        self.assertTrue((self._clone_of("alice/mytool") / ".git").is_dir())
        self.assertEqual([e["repository"] for e in self._entries()], ["mytool"])
        before = self.config.read_bytes()
        self.assertEqual(self._run("clone", ADDRESS)[0], 0)
        self.assertEqual(self.config.read_bytes(), before)

    def test_a_failed_clone_leaves_no_entry(self) -> None:
        self._serve("https", "alice/mytool")

        code, _, _ = self._run("clone", "https://github.com/alice/gone", ADDRESS)

        self.assertEqual(code, 1)
        self.assertEqual([e["repository"] for e in self._entries()], ["mytool"])
        self.assertFalse(self._clone_of("alice/gone").exists())

    def test_without_git_the_message_says_what_to_install(self) -> None:
        self._serve("https", "alice/mytool")

        with patch.dict(os.environ, {"PATH": str(self.root / "nowhere")}):
            code, _, err = self._run("clone", ADDRESS)

        self.assertEqual((code, self._entries()), (1, []))
        self.assertIn("git is not installed", err)
        self.assertIn("sudo apt install git", err)
        self.assertEqual(self._run("clone", ADDRESS)[0], 0)
        with patch.dict(os.environ, {"PATH": str(self.root / "nowhere")}):
            for command in ("install", "update"):
                with self.subTest(command=command):
                    shutil.rmtree(self._clone_of("alice/mytool"), ignore_errors=True)

                    code, out, err = self._run(command, "mytool")

                    self.assertEqual(code, 1)
                    self.assertIn("git is not installed", out + err)

    def test_a_folder_in_the_way_leaves_no_entry(self) -> None:
        self._serve("https", "alice/mytool")
        place = self._clone_of("alice/mytool")
        place.mkdir(parents=True)

        code, _, err = self._run("clone", ADDRESS)

        self.assertEqual((code, self._entries()), (1, []))
        self.assertIn("is no git repository", err)
        git(str(place), "init", "-b", "main")
        git(str(place), "remote", "add", "origin", "git@github.com:bob/other.git")
        self.assertEqual(self._run("clone", ADDRESS)[0], 1)
        git(str(place), "remote", "set-url", "origin", ADDRESS)
        self.assertEqual(self._run("clone", ADDRESS)[0], 0)
        self.assertEqual(len(self._entries()), 1)

    def test_no_spelling_of_the_address_gets_past_the_pins(self) -> None:
        self._serve("https", "alice/mytool")
        served = self.root / "https"
        (served / "Alice").symlink_to(served / "alice")
        (served / "alice" / "MyTool.git").symlink_to(served / "alice" / "mytool.git")
        self.config.with_name("list.yaml").write_text(PINNED, encoding="utf-8")

        for address in SPELLINGS:
            with self.subTest(address=address):
                self.assertEqual(self._run("clone", address)[0], 1)
                code, out, _ = self._add(address)

                self.assertEqual(code, 0)
                self.assertIn("0 added, 1 known", out)
                self.assertEqual(self._entries(), [])
                self.assertEqual(list(self.base.rglob(".git")), [])

    def test_a_wrong_name_stops_everything(self) -> None:
        self._serve("https", "alice/mytool")

        for names in ((ADDRESS, "mistyped"), ("github.com/alice/mytool",)):
            with self.subTest(names=names):
                code, _, err = self._run("clone", *names)

                self.assertEqual(code, 2)
                self.assertEqual(self._entries(), [])
                self.assertFalse(self.base.exists())
        self.assertIn(f"pkgmgr clone {ADDRESS}", err)

    def test_install_takes_no_address(self) -> None:
        work = self._serve("https", "alice/mytool")
        rule = f"install:\n\ttouch {self.root}/ran\n"
        (work / "Makefile").write_text(rule, encoding="utf-8")
        git(str(work), "add", "Makefile")
        self._publish(work)

        code, _, err = self._run("install", ADDRESS)

        self.assertEqual(code, 2)
        self.assertIn("pkgmgr clone", err)
        self.assertIn("pkgmgr install NAME", err)
        self.assertFalse(self.base.exists() or (self.root / "ran").exists())

    def test_the_address_decides_how_to_clone(self) -> None:
        for name in ("alice/mytool", "shipped/tool"):
            self._serve("https", name)
            with self.subTest(name=name):
                address = f"https://github.com/{name}"

                self.assertEqual(
                    self._run("clone", "--clone-mode", "ssh", address)[0], 1
                )
                code, out, _ = self._run("clone", address)

                self.assertEqual(code, 0)
                self.assertNotIn(QUESTION, out)
                self.assertEqual(self._origin(name), f"{address}.git")
        self.assertEqual([e["repository"] for e in self._entries()], ["mytool"])

    def test_the_entry_remembers_https(self) -> None:
        self._serve("https", "alice/mytool")
        self._serve("ssh", "alice/other")
        self._add(ADDRESS, "git@github.com:alice/other.git")

        for command in ("install", "update"):
            with self.subTest(command=command):
                self.assertEqual(self._run(command, "mytool", "other")[0], 0)

                self.assertEqual(self._origin("alice/mytool"), f"{ADDRESS}.git")
                self.assertEqual(
                    self._origin("alice/other"), "git@github.com:alice/other.git"
                )
                shutil.rmtree(self.base)

    def test_a_clone_over_ssh_does_not_remember_https(self) -> None:
        self._serve("ssh", "alice/mytool")

        self.assertEqual(self._run("clone", "--clone-mode", "ssh", ADDRESS)[0], 0)

        self.assertNotIn("clone_mode", self._entries()[0])

    def test_an_unknown_clone_mode_in_the_config_is_named(self) -> None:
        self._add(ADDRESS)
        text = self.config.read_text("utf-8")
        self.config.write_text(
            text.replace("clone_mode: https", "clone_mode: ftp"), encoding="utf-8"
        )

        code, _, err = self._run("clone", "mytool")

        self.assertEqual(code, 1)
        self.assertIn("clone_mode of 'mytool'", err)


if __name__ == "__main__":
    unittest.main()
