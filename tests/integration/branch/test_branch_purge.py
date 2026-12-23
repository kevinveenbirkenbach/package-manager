from __future__ import annotations

import os
import unittest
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


if __name__ == "__main__":
    unittest.main()
