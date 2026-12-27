from __future__ import annotations

import shutil
import unittest

import yaml

from tests.integration.cli.add._case import AddCase
from tests.support.git_sandbox import git

DEFAULTS_THAT_CONFIG_UPDATE_COPIED = """\
directories:
  repositories: ~/Repositories/
  binaries: ~/.local/bin/
repositories:
  - provider: github.com
    account: shipped
    repository: tool
    alias: tl
    verified:
      gpg_keys: [0123456789ABCDEF, FEDCBA9876543210]
"""
USER_CONFIG = """\
# mine
repositories:
  - provider: github.com
    account: alice
    repository: Found
    verified: {{commit: {commit}}}
    ignore: true
    alias: fnd
  - provider: github.com
    account: alice
    repository: empty
    verified: {{}}
    ignore: true
    alias: emp
  - provider: github.com
    account: alice
    repository: plain
    command: null
    description: a tool of mine
  - provider: github.com
    account: alice
    repository: ported
    port: 2222
  - provider: github.com
    account: alice
    repository: moved
    directory: {moved}
  - provider: git.example
    account: alice
    repository: Twin
  - provider: git.example
    account: alice
    repository: twin
"""
TWINS = "https://git.example/"
TWIN = """\
  - provider: git.example
    account: alice
    repository: {name}
"""
SHIPPED_IN_CAPITALS = """\
  - provider: github.com
    account: Shipped
    repository: Tool
"""


class ExistingConfigTests(AddCase):
    """
    Attributes:
        pinned: the commit that the entry `Found` pins, as `config init` of
            version 2.24.1 wrote it.
        moved: the folder of the entry `moved`.
    """

    def setUp(self) -> None:
        super().setUp()
        self.found = self._serve("ssh", "alice/Found")
        self.pinned = git(str(self.found), "rev-parse", "HEAD")
        self._serve("ssh", "alice/plain")
        self._serve("port", "alice/ported")
        self.moved = self._folder("old/moved", "git@github.com:alice/moved.git")
        self.config.with_name("list.yaml").write_text(
            DEFAULTS_THAT_CONFIG_UPDATE_COPIED, encoding="utf-8"
        )
        self.config.write_text(
            USER_CONFIG.format(commit=self.pinned, moved=self.moved), encoding="utf-8"
        )

    def test_every_name_leads_to_the_same_folder(self) -> None:
        known = self._clone_of("")
        for name, folder in (
            ("tl", known / "shipped" / "tool"),
            ("fnd", known / "alice" / "Found"),
            ("github.com/alice/plain", known / "alice" / "plain"),
            ("moved", self.moved),
        ):
            with self.subTest(name=name):
                self.assertEqual(self._run("path", name)[:2], (0, f"{folder}\n"))
        listed = self._run("list")[1]
        for name, shown in (("tool", True), ("plain", True), ("Found", False)):
            with self.subTest(name=name):
                self.assertEqual(name in listed, shown, listed)

    def test_two_entries_that_differ_in_capitals_stay_two(self) -> None:
        for name in ("Twin", "twin"):
            with self.subTest(name=name):
                folder = self.base / "git.example" / "alice" / name

                self.assertEqual(self._run("path", name)[1], f"{folder}\n")
        folder.mkdir(parents=True)
        mirror = "git@git.example:alice/copy.git"
        (folder / "MIRRORS").write_text(f"{mirror}\n", encoding="utf-8")
        merge = ("mirror", "merge", "file", "config", "twin")
        self.assertEqual(self._run(*merge)[0], 0)
        kept = {e["repository"]: e.get("mirrors", {}) for e in self._entries()}
        self.assertEqual(kept["Twin"], {})
        self.assertIn(mirror, kept["twin"].values())

    def test_an_entry_beside_a_default_one_in_other_capitals_stays(self) -> None:
        default = self.config.with_name("list.yaml")
        twin = TWIN.format(name="Twin")
        default.write_text(f"{default.read_text('utf-8')}{twin}", encoding="utf-8")
        mine = self.config.read_text("utf-8")
        self.config.write_text(f"{mine}{SHIPPED_IN_CAPITALS}", encoding="utf-8")

        for name in ("Twin", "twin", "tool", "Tool", "github.com/shipped/tool"):
            with self.subTest(name=name):
                code, folder, err = self._run("path", name)

                self.assertEqual(code, 0, err)
                self.assertTrue(folder.lower().endswith(f"/{name.lower()}\n"), folder)
        self.assertNotEqual(self._run("path", "Twin"), self._run("path", "twin"))

    def test_two_entries_that_differ_in_capitals_are_both_cloned(self) -> None:
        for name in ("Twin", "twin"):
            self._serve("https", f"alice/{name}")
        rewrite = f"url.file://{self.root}/https/.insteadOf"
        git(str(self.root), "config", "--global", "--add", rewrite, TWINS)

        code, out, err = self._run("clone", f"{TWINS}alice/Twin", f"{TWINS}alice/twin")

        self.assertEqual(code, 0, out + err)
        for name in ("Twin", "twin"):
            self.assertTrue((self.base / "git.example" / "alice" / name).is_dir())

    def test_a_name_is_cloned_from_the_same_address(self) -> None:
        for name, address in (
            ("plain", "git@github.com:alice/plain.git"),
            ("ported", "ssh://git@github.com:2222/alice/ported.git"),
            ("Found", "git@github.com:alice/Found.git"),
        ):
            with self.subTest(name=name):
                self.assertEqual(self._run("clone", name)[0], 0)

                clone = str(self._clone_of(f"alice/{name}"))
                self.assertEqual(git(clone, "config", "remote.origin.url"), address)

    def test_a_pinned_commit_stops_a_pull_and_a_clone(self) -> None:
        self.assertEqual(self._run("clone", "Found")[0], 0)
        clone = self._clone_of("alice/Found")
        self._publish(self.found)

        code, out, _ = self._run("pull", "Found")
        self.assertEqual(code, 1)
        self.assertIn(self.pinned, out)
        self.assertEqual(git(str(clone), "rev-parse", "HEAD"), self.pinned)
        self.assertEqual(self._run("pull", "Found", "--no-verification")[0], 0)
        self.assertNotEqual(git(str(clone), "rev-parse", "HEAD"), self.pinned)
        shutil.rmtree(clone)
        self.assertEqual(self._run("clone", "Found")[0], 1)

    def test_no_command_changes_the_files(self) -> None:
        files = sorted(self.config.parent.iterdir())
        before = [file.read_bytes() for file in files]

        for line in (
            ("list", "--all"),
            ("config", "show"),
            ("clone", "plain"),
            ("pull", "plain"),
            ("status", "plain"),
            ("update", "plain", "--preview"),
            ("install", "plain", "--preview"),
        ):
            with self.subTest(line=line):
                self.assertEqual(self._run(*line)[0], 0)

        self.assertEqual(sorted(self.config.parent.iterdir()), files)
        self.assertEqual([file.read_bytes() for file in files], before)

    def test_a_new_entry_leaves_the_others_as_they_are(self) -> None:
        before = yaml.safe_load(self.config.read_text("utf-8"))["repositories"]

        self.assertEqual(self._add("https://github.com/alice/new", self.moved)[0], 0)

        self.assertEqual(self._add("https://git.example/alice/twin")[0], 0)
        self.assertEqual(self._entries()[:-1], before)
        self.assertEqual(self._entries()[-1]["repository"], "new")


if __name__ == "__main__":
    unittest.main()
