from __future__ import annotations

import unittest
from unittest.mock import patch

from pkgmgr.actions.branch.sweep import classify
from pkgmgr.core.git.errors import GitRunError
from tests.integration.test_branch_gc import GcFixture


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


if __name__ == "__main__":
    unittest.main()
