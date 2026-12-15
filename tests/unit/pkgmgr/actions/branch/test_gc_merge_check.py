from __future__ import annotations

import unittest
from unittest.mock import patch

from pkgmgr.actions.branch.sweep import classify
from pkgmgr.core.git.errors import GitRunError
from tests.integration.test_branch_gc import GcFixture
from tests.support.git_sandbox import git


class TestFailedMergeCheck(GcFixture, unittest.TestCase):
    def test_failed_merge_check_keeps_the_branch_and_scans_on(self) -> None:
        real_git = classify._git

        def timing_out(args: list[str], cwd: str) -> str:
            if args[0] == "cherry" and self.squashed_sha in args:
                raise GitRunError("git cherry timed out after 60 s")
            return real_git(args, cwd)

        with patch.object(classify, "_git", side_effect=timing_out):
            items = self._items(self._plan(host_ns=True, cwds={}))

        squashed = items["squashed"]
        self.assertEqual(squashed.state, "unmerged")
        self.assertFalse(squashed.merged)
        self.assertTrue(squashed.skip.startswith("merge check failed: "))
        self.assertFalse(squashed.eligible)
        self.assertEqual(items["merged"].state, "merged-clean")

    def test_failed_local_ancestry_check_keeps_the_branch_and_scans_on(self) -> None:
        git(self.repo, "branch", "local-only", "merged")
        git(self.repo, "branch", "local-other", "merged")
        real_ancestor_action = classify._ancestor_action

        def action_check_times_out(repo: classify.Repo, item: classify.Item) -> list:
            if item.branch != "local-only":
                return real_ancestor_action(repo, item)
            with patch.object(
                classify,
                "_is_ancestor",
                side_effect=GitRunError("git merge-base timed out after 60 s"),
            ):
                return real_ancestor_action(repo, item)

        with patch.object(
            classify, "_ancestor_action", side_effect=action_check_times_out
        ):
            items = self._items(self._plan(host_ns=True, cwds={}, scope="local"))

        failed = items["local-only"]
        self.assertEqual(failed.state, "unmerged")
        self.assertTrue(failed.skip.startswith("merge check failed: "))
        self.assertFalse(failed.eligible)
        self.assertEqual(items["local-other"].actions, ["local-branch"])


if __name__ == "__main__":
    unittest.main()
