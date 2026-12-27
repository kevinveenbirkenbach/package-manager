from __future__ import annotations

import os
import unittest
from collections.abc import Callable
from functools import partial
from unittest.mock import Mock, patch

from pkgmgr.actions.branch.sweep.holds import losses
from tests.integration.branch.test_branch_gc_losses import LossFixture
from tests.support.git_sandbox import git


class TestPurgeNamesTheLoss(LossFixture, unittest.TestCase):
    def _late_commits(self, branch: str, count: int) -> None:
        """
        Args:
            branch: a branch on origin that gets commits nobody has here.
            count: how many.
        """
        tip = git(self.repo, "rev-parse", "main")
        tree = git(self.repo, "rev-parse", "main^{tree}")
        for number in range(count):
            tip = git(self.repo, "commit-tree", "-p", tip, "-m", f"{number}", tree)
        git(self.repo, "push", "origin", f"{tip}:refs/heads/{branch}")

    def test_the_commits_of_a_changed_worktree_are_counted(self) -> None:
        self._write(self.dirty_wt, "own.txt")
        git(self.dirty_wt, "add", "own.txt")
        git(self.dirty_wt, "commit", "-m", "own")

        said = self._purge("dirty", "n")

        self.assertIn("dirty: 1 paths", said)
        self.assertIn("unmerged: 1 commits not in origin/main", said)

    def test_commits_only_the_server_has_are_counted(self) -> None:
        git(self.repo, "branch", "behind", "main")
        self._late_commits("behind", 2)

        said = self._purge("behind", "n")

        self.assertIn("unmerged: 2 commits not in origin/main", said)
        self.assertIn("remote-branch:origin", said)

    def test_commits_and_changes_of_a_submodule_are_named(self) -> None:
        head = git(self.dirty_wt, "rev-parse", "HEAD")
        link = f"160000,{head},sub"
        git(self.dirty_wt, "update-index", "--add", "--cacheinfo", link)

        said = self._purge("dirty", "n")

        self.assertIn("submodules", said)
        self.assertIn("commits and changes only they hold go too", said)

    def test_what_stays_is_named_with_its_reason_and_not_asked(self) -> None:
        git(self.repo, "worktree", "lock", "--reason", "in use", self.dirty_wt)
        for name, reason in (("wip", "open-pr #3"), ("dirty", "lock: in use")):
            with self.subTest(name=name):
                asked = Mock()
                self.assertIn(reason, self._purge(name, "y", asked))
                asked.assert_not_called()

        self.assertTrue(os.path.isdir(self.dirty_wt))
        self.assertNotEqual(git(self.repo, "branch", "--list", "wip"), "")

    def test_what_nobody_can_check_stays_and_is_named(self) -> None:
        with patch.object(losses, "MOUNTINFO", os.path.join(self.root, "none")):
            said = self._purge("dirty", "y")

        self.assertIn("mount table unreadable", said)
        self.assertTrue(os.path.isdir(self.dirty_wt))


class TestPurgeOfWhatNobodyCanRead(LossFixture, unittest.TestCase):
    def _submodule(self) -> None:
        head = git(self.dirty_wt, "rev-parse", "HEAD")
        link = f"160000,{head},sub"
        git(self.dirty_wt, "update-index", "--add", "--cacheinfo", link)

    def _filter(self) -> None:
        git(self.repo, "config", "filter.demo.clean", "true")

    def _broken_index(self) -> None:
        git_dir = git(self.dirty_wt, "rev-parse", "--absolute-git-dir")
        self._write(git_dir, "index", text="broken")

    def _inner(self, *parts: str) -> str:
        inner = os.path.join(self.dirty_wt, *parts)
        git(self.root, "clone", self.origin, inner)
        self._write(inner, "notes", "one.txt")
        return inner

    def _assert_kept(self, work: Callable[[], object]) -> str:
        """
        Args:
            work: what happens while the question waits.

        Returns:
            What the purge of dirty said, which nothing was deleted by.
        """
        said = self._purge("dirty", "y", work)
        self.assertIn("skipped", said)
        self.assertTrue(os.path.isfile(os.path.join(self.dirty_wt, "scratch.txt")))
        return said

    def test_own_changes_beside_a_submodule_are_counted(self) -> None:
        self._submodule()

        said = self._purge("dirty", "n")

        self.assertIn("commits and changes only they hold go too", said)
        self.assertIn("dirty: 1 paths", said)

    def test_work_added_while_the_question_waits_is_kept(self) -> None:
        for number, prepare in enumerate(
            (self._submodule, self._filter, self._broken_index)
        ):
            with self.subTest(prepare=prepare.__name__):
                prepare()
                new = f"new{number}.txt"
                self._assert_kept(partial(self._write, self.dirty_wt, new))

    def test_a_checkout_in_the_worktree_is_named_and_watched(self) -> None:
        self._ignore("hidden/")
        for parts in (("tools", "inner"), ("hidden", "inner")):
            with self.subTest(parts=parts):
                inner = self._inner(*parts)
                said = self._assert_kept(partial(self._write, inner, "notes", "2.txt"))
                self.assertIn(f"{'/'.join(parts)} is a git checkout", said)

    def test_a_locked_worktree_in_the_worktree_keeps_it(self) -> None:
        inner = os.path.join(self.dirty_wt, "inner")
        git(self.repo, "worktree", "add", "-b", "inner", inner)
        git(self.repo, "worktree", "lock", "--reason", "in use", inner)
        asked = Mock()

        said = self._purge("dirty", "y", asked)

        asked.assert_not_called()
        self.assertIn(f"lock: in use, of the worktree {inner} in it", said)
        self.assertTrue(os.path.isdir(inner))


if __name__ == "__main__":
    unittest.main()
