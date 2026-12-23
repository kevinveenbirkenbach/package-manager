from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout

from pkgmgr.actions.branch import gc
from tests.integration.test_branch_gc import GcFixture
from tests.support.git_sandbox import git


class TestCleanupRoots(GcFixture, unittest.TestCase):
    def _apply(self, roots: list[str], scope: str, branch: str) -> int:
        with (
            self._host({}),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            return gc.cleanup(
                roots,
                scope=scope,
                apply=True,
                as_json=True,
                include=[branch],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )

    def test_a_checkout_whose_git_dir_lies_elsewhere_is_cleaned(self) -> None:
        inner = os.path.join(self.repo, "sub")
        allow = "protocol.file.allow=always"
        git(self.repo, "-c", allow, "submodule", "add", "--quiet", self.origin, "sub")
        apart = os.path.join(self.root, "apart")
        elsewhere = f"--separate-git-dir={self.root}/apart.git"
        git(self.root, "clone", "--quiet", elsewhere, self.origin, apart)
        outer = git(self.repo, "for-each-ref")

        for checkout in (inner, apart):
            for scope in ("branch", "all"):
                with self.subTest(checkout=os.path.basename(checkout), scope=scope):
                    git(checkout, "branch", "--no-track", "done", "origin/merged")
                    root = gc.main_repo_root(os.path.join(checkout, "."))

                    self.assertEqual(self._apply([root], scope, "done"), 0)
                    self.assertEqual(git(checkout, "branch", "--list", "done"), "")

        self.assertEqual(git(self.repo, "for-each-ref"), outer)

    def test_a_broken_repository_does_not_stop_the_others(self) -> None:
        broken = os.path.join(self.root, "broken")
        os.makedirs(os.path.join(broken, ".git"))

        code = self._apply([broken, self.repo], "all", "merged")

        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(self.merged_wt))


if __name__ == "__main__":
    unittest.main()
