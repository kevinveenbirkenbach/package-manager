from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pkgmgr.actions.branch.sweep import changes
from tests.integration.cli.unsaved._case import EXCLUDE, UnsavedCase
from tests.integration.repository.test_repository_delete import write
from tests.support.cli import run_cli
from tests.support.git_sandbox import git, removed_submodule


class TestWhatItAdmits(UnsavedCase):
    def test_the_answer_names_its_limits(self) -> None:
        path = self._pushed("demo")
        git(path, "tag", "v1")
        write(path, EXCLUDE, "data.sqlite\n")
        write(path, "data.sqlite")
        limits = [
            "Not checked: tags, submodules,",
            "ignored files such as data.sqlite and caches,",
            "folders that are in no config.",
        ]
        code, lines = self._unsaved()
        self.assertEqual((code, lines[-3:]), (0, limits))
        write(path, "notes.txt")
        code, lines = self._unsaved()
        self.assertEqual((code, lines[-3:]), (3, limits))

    def test_a_submodule_is_named_as_not_checked(self) -> None:
        self._pushed("clean")
        self._submodule(self._pushed("present"))
        origin = os.path.join(self.root, "past", "origin.git")
        removed_submodule(self._pushed("past"), origin)

        code, lines = self._unsaved()

        self.assertEqual(code, 0)
        self.assertIn("Not checked: tags, submodules (present, past),", lines)
        self.assertEqual(
            {name: entry["unchecked"] for name, entry in self._json().items()},
            {"clean": [], "present": ["submodules"], "past": ["submodules"]},
        )

    def test_files_that_git_only_points_to_are_named_as_not_checked(self) -> None:
        self._pushed("clean")
        os.makedirs(os.path.join(self._pushed("empty"), ".git/lfs/objects/ab"))
        for name, store in (("film", "lfs/objects/ab"), ("song", "annex/objects/k")):
            write(self._pushed(name), f".git/{store}/content")
            self.assertIn("nothing checks whether a server has", self._refused(name))

        code, lines = self._unsaved()

        self.assertEqual(code, 0)
        self.assertIn("files of Git LFS or git-annex (film, song),", lines)
        large = ["large-files"]
        self.assertEqual(
            {name: entry["unchecked"] for name, entry in self._json().items()},
            {"clean": [], "empty": [], "film": large, "song": large},
        )

    def test_clean_repositories_are_only_counted(self) -> None:
        for name in ("tidy", "neat"):
            self._pushed(name)
        for name in ("away", "far", "off"):
            self._configured(name)
        write(self._pushed("demo"), "notes.txt")

        _, out, err = run_cli(["unsaved"], self.ctx)

        self.assertEqual(
            out.splitlines()[:5],
            [
                "demo  notes.txt is new",
                "",
                "Looked at 3 repositories.",
                "1 holds work that is only here.",
                "2 are clean. 3 are not cloned.",
            ],
        )
        self.assertEqual(err, "")
        for name in ("tidy", "neat", "away", "far", "off"):
            self.assertNotIn(name, out)
        states = self._states()
        self.assertEqual((states["tidy"], states["away"]), ("clean", "absent"))


class TestWhatItCannotRead(UnsavedCase):
    def _reason(self, name: str) -> str:
        """
        Args:
            name: the only repository to look at.

        Returns:
            Why it cannot be read, as the JSON says it; the text has to say
            the same, and both runs have to exit 1.
        """
        code, lines = self._unsaved(name)
        self.assertEqual(code, 1)
        self.assertIn("1 could not be checked completely.", lines)
        entry = self._json(name)[name]
        self.assertEqual(entry["state"], "unreadable")
        self.assertIn(entry["reason"], lines[0])
        return entry["reason"]

    def test_a_place_that_is_no_working_copy_is_unreadable(self) -> None:
        os.symlink(self._pushed("real"), self._configured("link"))
        os.symlink("nowhere", self._configured("lost"))
        write(self._configured("folder"), "notes.txt")
        self.assertIn("a symbolic link to", self._reason("link"))
        self.assertIn("a symbolic link to", self._reason("lost"))
        self.assertIn("it is no git repository", self._reason("folder"))

        git(self.root, "init", self.base)
        self.assertIn(f"inside the git repository {self.base}", self._reason("folder"))

    def test_a_link_whose_target_is_no_utf_8_does_not_stop_the_others(self) -> None:
        path = self._pushed("odd")
        os.symlink(b"\xff", os.path.join(path.encode(), b"link"))
        git(path, "add", "link")
        write(self._pushed("demo"), "notes.txt")
        self.assertIn("not UTF-8", self._reason("odd"))
        self.assertEqual(self._states(), {"odd": "unreadable", "demo": "unsaved"})

    def test_an_ignored_folder_nobody_can_read_hides_no_other_work(self) -> None:
        path = self._pushed("demo")
        write(path, EXCLUDE, "data/\n")
        write(path, "data/x")
        write(path, "notes.txt")
        walk = os.walk

        def closed(top: str, onerror=None, **options: object):
            if not top.endswith("/demo/data"):
                return walk(top, onerror=onerror, **options)
            onerror(PermissionError(13, "Permission denied", top))
            return iter(())

        with patch("os.walk", closed):
            self.assertEqual(self._reason("demo"), "data cannot be read")
            entry = self._json()["demo"]
        self.assertEqual(entry["places"][0]["losses"][0]["names"], ["notes.txt"])

    def test_a_worktree_that_cannot_be_read_is_named(self) -> None:
        linked = self._linked(self._pushed("demo"), ".worktrees/two", "-b", "two")
        write(linked, ".git", "no gitdir line")
        self.assertIn(
            f"{linked}: its state cannot be read", self._json()["demo"]["reason"]
        )
        code, lines = self._unsaved()
        self.assertEqual(code, 1)
        self.assertIn("      in the worktree two", lines)

    def test_an_entry_without_a_name_does_not_stop_the_others(self) -> None:
        write(self._pushed("demo"), "notes.txt")
        self.repos.append({"provider": "github.com", "repository": "lost"})
        code, lines = self._unsaved()
        self.assertEqual(code, 1)
        self.assertIn("demo             notes.txt is new", lines)
        reason = "unreadable: its config entry has no account"
        self.assertIn(f"github.com/lost  {reason}", lines)

    def test_an_entry_with_only_a_directory_is_looked_at(self) -> None:
        path = self._pushed("demo")
        self.repos[:] = [{"directory": path}]
        write(path, "notes.txt")
        self.assertEqual(self._unsaved()[1][0], f"{path}  notes.txt is new")

    def test_a_git_that_fails_is_no_clean_repository(self) -> None:
        self._pushed("demo")
        with patch.object(changes, "INDEX", ("ls-files", "--no-such-option")):
            self.assertIn("its state cannot be read", self._reason("demo"))


if __name__ == "__main__":
    unittest.main()
