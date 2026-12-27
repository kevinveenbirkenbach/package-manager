from __future__ import annotations

import os
import unittest

from pkgmgr.actions.branch import close_branch_at
from tests.integration.branch.test_branch_close_drop import BranchFixture
from tests.support.git_sandbox import git


class TestCloseIntoTheBase(BranchFixture, unittest.TestCase):
    def test_commits_only_the_local_base_has_are_not_pushed_with_it(self) -> None:
        self._feature()
        git(self.repo, "checkout", "main")
        self._commit(self.repo, "own.txt")
        git(self.repo, "checkout", "feat")
        before = self._refs()
        tip = git(self.repo, "rev-parse", "feat")

        for close in (
            lambda: self._close("feat"),
            lambda: close_branch_at("feat", tip),
        ):
            os.chdir(self.repo)
            with self.assertRaisesRegex(RuntimeError, r"'main' .*\(1\).*Push them"):
                close()
            self.assertEqual(self._refs(), before)

        git(self.repo, "push", "origin", "main")
        self._close("feat")
        self.assertEqual(self._branches(self.origin), ["main"])

    def test_a_close_goes_on_from_a_merge_that_was_not_pushed(self) -> None:
        for option in ("--ff", "--no-ff"):
            with self.subTest(option=option):
                sha = self._feature()
                git(self.repo, "checkout", "main")
                git(self.repo, "merge", option, "-m", "earlier try", "feat")

                self._close("feat")

                self.assertIn("refs/heads/main", self._holds(sha))
                self.assertEqual(self._branches(self.origin), ["main"])

    def test_a_merge_that_did_not_land_keeps_the_branch(self) -> None:
        self._feature()
        git(self.repo, "config", "branch.main.mergeOptions", "--no-commit")
        kept = git(self.origin, "for-each-ref")

        with self.assertRaisesRegex(RuntimeError, "nothing was pushed"):
            self._close()

        self.assertIn("feat", self._branches(self.repo))
        self.assertEqual(git(self.origin, "for-each-ref"), kept)
