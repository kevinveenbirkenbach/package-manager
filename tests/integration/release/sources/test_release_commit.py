from __future__ import annotations

import shlex
import unittest
from unittest.mock import patch

from pkgmgr.core.git import run
from tests.integration.release._case import TAG, ReleaseCase, git

FIX = ("release", "patch", "-m", "Fix", "--force", "--no-publish")
STAGED = (
    "echo theirs > hooked.txt",
    "git add hooked.txt",
    "echo later > hooked.txt",
)
THEIRS = ("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "theirs")


class ReleaseCommitTests(ReleaseCase):
    def setUp(self) -> None:
        super().setUp()
        self.hook("pre-commit", "echo hook > hooked.txt", "git add hooked.txt")

    def test_what_somebody_stages_during_the_commit_stays_staged(self) -> None:
        self.hook("post-commit", "unset GIT_INDEX_FILE", *STAGED)

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertEqual(git(self.repo, "show", "HEAD:hooked.txt"), "hook")
        self.assertEqual(git(self.repo, "show", ":hooked.txt"), "theirs")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "MM hooked.txt")

    def test_what_somebody_stages_before_a_failure_stays_staged(self) -> None:
        self.signs_with(*STAGED, "exit 1")
        head = git(self.repo, "rev-parse", "HEAD")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.repo, "show", ":hooked.txt"), "theirs")
        self.assertIn("hooked.txt: that changed while the release was running", out)

    def test_a_commit_below_the_release_one_is_not_released(self) -> None:
        made: list[str] = []

        def commit(args: list[str], **kwargs: object) -> str:
            if args[0] == "commit" and not (kwargs.get("preview") or made):
                made.append(git(self.repo, *THEIRS))
                git(self.repo, "update-ref", "HEAD", made[0])
            return run(args, **kwargs)

        with patch("pkgmgr.actions.release.workflow.run", commit):
            code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        self.assertIn(made[0][:10], out)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), made[0])
        self.assertEqual(git(self.repo, "status", "--porcelain"), "?? hooked.txt")
        self.assertEqual(git(self.repo, "tag"), "")
        self.assertEqual(self._tip(self.canonical, TAG), "")

        self.assert_goes_on(out)

    def test_a_printed_command_names_a_branch_with_shell_signs(self) -> None:
        git(self.repo, "switch", "-q", "-c", "feat;true")
        git(self.repo, "push", "-q", "-u", "origin", "feat;true")

        code, out = self.pkgmgr(*FIX[:-2], "--no-publish", "--close", typed="y\nn\n")

        self.assertEqual(code, 1, out)
        printed = out.rpartition("run ")[2].partition(f" in {self.repo}")[0]
        words = ["pkgmgr", "branch", "close", "feat;true"]
        self.assertEqual(shlex.split(printed), words)


if __name__ == "__main__":
    unittest.main()
