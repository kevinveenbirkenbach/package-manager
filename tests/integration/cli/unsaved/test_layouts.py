from __future__ import annotations

import os
import shutil
import subprocess
import unittest

from tests.integration.cli.unsaved._case import EXCLUDE, UnsavedCase
from tests.integration.repository.test_repository_delete import write
from tests.support.git_sandbox import git


class TestLayouts(UnsavedCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self._pushed("demo")

    def test_a_git_directory_that_lies_apart(self) -> None:
        apart = os.path.join(self.root, "apart.git")
        git(self.path, "init", "--separate-git-dir", apart)
        self.assertEqual(self._states(), {"demo": "clean"})
        write(self.path, "notes.txt")
        self.assertEqual(self._states(), {"demo": "unsaved"})

    def test_a_worktree_that_the_config_names_and_somebody_moved(self) -> None:
        main = os.path.join(self.root, "main")
        os.rename(self.path, main)
        self._linked(main, os.path.join(self.root, "two"), "--detach")
        os.rename(os.path.join(self.root, "two"), self.path)
        self._commit(self.path, "loose.txt")
        found = self._json()["demo"]
        loss = {"kind": "commits", "names": ["the detached HEAD"]}
        self.assertEqual(
            (found["places"], found["unchecked"]),
            ([{"directory": self.path, "losses": [loss]}], []),
        )

    def test_the_main_folder_is_looked_into_from_a_worktree(self) -> None:
        main = os.path.join(self.root, "main")
        os.rename(self.path, main)
        self._linked(main, self.path, "-b", "two")
        write(main, "notes.txt")
        places = self._json()["demo"]["places"]
        self.assertEqual([place["directory"] for place in places], [main])
        git(main, "config", "core.bare", "true")
        found = self._json()["demo"]
        self.assertEqual(found["state"], "unreadable")
        self.assertIn(f"{main}: its state cannot be read", found["reason"])

    def test_worktrees_beside_a_bare_git_directory(self) -> None:
        shutil.rmtree(self.path)
        origin = os.path.join(self.root, "demo", "origin.git")
        git(self.root, "clone", "--bare", origin, os.path.join(self.path, ".git"))
        linked = os.path.join(self.path, "main")
        git(self.path, "worktree", "add", linked, "main")
        write(linked, "notes.txt")
        found = self._json()["demo"]
        self.assertEqual(found["state"], "unreadable")
        self.assertEqual([place["directory"] for place in found["places"]], [linked])

    def test_a_worktree_of_a_bare_git_directory(self) -> None:
        bare = os.path.join(self.root, "bare")
        shutil.rmtree(self.path)
        origin = os.path.join(self.root, "demo", "origin.git")
        git(self.root, "clone", "--bare", origin, os.path.join(bare, ".git"))
        git(bare, "update-ref", "refs/remotes/origin/main", "main")
        git(bare, "worktree", "add", self.path, "main")
        git(bare, "worktree", "add", "--detach", os.path.join(bare, "topic", "a"))
        self.assertEqual(self._states(), {"demo": "clean"})
        write(bare, "notes.txt")
        found = self._json()["demo"]
        self.assertEqual(found["state"], "unreadable")
        self.assertIn(f"{bare}: its state cannot be read", found["reason"])

    def test_a_worktree_in_a_folder_that_is_named_like_a_secret(self) -> None:
        for branch in ("token/refresh", "token/a/b"):
            self._linked(self.path, f".worktrees/{branch}", "-b", branch)
        self.assertEqual(self._states(), {"demo": "clean"})
        write(self.path, ".worktrees/token/a/notes.txt")
        losses = self._json()["demo"]["places"][0]["losses"]
        self.assertEqual(losses, [{"kind": "ignored", "names": [".worktrees/token"]}])

    def test_a_worktree_hides_no_secret_beside_it(self) -> None:
        self._linked(self.path, ".worktrees/token/refresh", "-b", "token/refresh")
        write(self.path, ".worktrees/zz/.env")
        write(self.path, EXCLUDE, ".worktrees/\n")
        losses = self._json()["demo"]["places"][0]["losses"]
        self.assertEqual(losses, [{"kind": "ignored", "names": [".worktrees/zz/.env"]}])


class TestWhatGitStatusHides(UnsavedCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self._pushed("demo")

    def _assert_loss(self, kind: str, name: str) -> None:
        """
        Args:
            kind: the only kind of work in demo.
            name: the only name of it.
        """
        places = self._json()["demo"]["places"]
        losses = [{"kind": kind, "names": [name]}]
        self.assertEqual(places, [{"directory": self.path, "losses": losses}])
        self.assertIn(name, self._refused("demo"))

    def test_a_repository_that_somebody_made_in_a_tracked_folder(self) -> None:
        self._commit(self.path, "lib/a.txt")
        git(self.path, "push", "origin", "main")
        git(self.path, "init", "lib")
        self._assert_loss("ignored", "lib")

    def test_a_staged_edit_below_another_checkout(self) -> None:
        self._commit(self.path, "pub/a.txt")
        git(self.path, "push", "origin", "main")
        shutil.rmtree(os.path.join(self.path, "pub"))
        git(self.path, "worktree", "add", "-b", "pages", "pub")
        self.assertEqual(self._states(), {"demo": "clean"})
        blob = git(self.path, "hash-object", "-w", ".git/HEAD")
        staged = f"100644,{blob},pub/a.txt"
        git(self.path, "update-index", "--cacheinfo", staged)
        self._assert_loss("files", "pub/a.txt")
        self.assertNotIn("is a git checkout", self._refused("demo"))

    def test_a_file_in_place_of_a_submodule(self) -> None:
        self._submodule(self.path)
        self.assertEqual(self._states(), {"demo": "clean"})
        write(self.path, "sub", "work")
        self._assert_loss("files", "sub")

    def test_edits_that_a_squash_merge_put_aside(self) -> None:
        self._commit(self.path, "other.txt")
        git(self.path, "checkout", "-b", "topic", "HEAD~1")
        write(self.path, "init.txt", "topic")
        git(self.path, "commit", "-am", "topic")
        git(self.path, "checkout", "main")
        write(self.path, "init.txt", "main")
        git(self.path, "commit", "-am", "main")
        git(self.path, "push", "origin", "main", "topic")
        write(self.path, "other.txt", "edited")
        with self.assertRaises(subprocess.CalledProcessError):
            git(self.path, "merge", "--squash", "--autostash", "topic")
        git(self.path, "restore", "--staged", "--worktree", ".")
        self._assert_loss("operation", "merge")


if __name__ == "__main__":
    unittest.main()
