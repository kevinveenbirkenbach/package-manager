from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.integration.release._case import TAG, ReleaseCase, git

NEXT = "refs/tags/v0.0.2"
FIX = ("release", "patch", "-m", "Fix", "--force")
LATIN = os.fsdecode(b"odd\xff")
ODD_TAG = Path(__file__).with_name("odd_tag_hook.sh")


class ServerTagsTests(ReleaseCase):
    def _elsewhere(self, name: str) -> str:
        """
        Args:
            name: a tag of the checkout.

        Returns:
            The commit it is on from now on, which no branch has.
        """
        tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        commit = git(self.repo, "commit-tree", tree, "-p", self.init, "-m", "elsewhere")
        git(self.repo, "tag", name, commit)
        return commit

    def test_a_tag_that_alone_has_its_commits_stays(self) -> None:
        kept = self._elsewhere("backup")
        git(self.canonical, "tag", "backup", self.init)
        for command in (FIX, ("release", "patch", "-m", "Fix", "--prepare")):
            with self.subTest(command=command):
                before = self.left_behind()

                code, out = self.pkgmgr(*command)

                self.assertEqual(code, 1, out)
                self.assertIn("backup", out)
                self.assertEqual(self.left_behind(), before)
                self.assertEqual(self._tip(self.repo, "refs/tags/backup"), kept)
                self.assertEqual(self._tip(self.canonical, TAG), "")

        self.assertEqual(self.run_printed(out), 0, out)
        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertEqual(self._tip(self.repo, "refs/tags/kept-backup"), kept)
        self.assertEqual(self._tip(self.repo, "refs/tags/backup"), self.init)

    def test_a_tag_on_a_branch_follows_the_server_and_that_is_said(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "tag", "stable", head)
        git(self.canonical, "tag", "stable", self.init)

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertEqual(self._tip(self.repo, "refs/tags/stable"), self.init)
        self.assertIn(head, out)

    def test_new_commits_and_tags_of_the_server_arrive(self) -> None:
        git(self.canonical, "tag", "other", self.init)
        tree = git(self.canonical, "rev-parse", "feat^{tree}")
        new = git(self.canonical, "commit-tree", tree, "-p", "feat", "-m", "new")
        git(self.canonical, "update-ref", "refs/heads/feat", new)

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%s", "HEAD^"), "new")
        self.assertEqual(self._tip(self.repo, "refs/tags/other"), self.init)

    def test_the_preview_shows_the_version_after_the_newest_one(self) -> None:
        git(self.canonical, "tag", "v0.0.1", self.init)

        code, out = self.pkgmgr("release", "patch", "-m", "Fix", typed="y\n")

        self.assertEqual(code, 0, out)
        shown, _, done = out.partition("Running REAL release")
        self.assertIn("0.0.2", shown)
        self.assertNotIn("New version:     0.0.1", shown)
        self.assertIn("0.0.2", done)

    def test_only_the_version_that_was_confirmed_is_released(self) -> None:
        def confirm() -> bool:
            git(self.canonical, "tag", "v0.0.1", self.init)
            return True

        head = git(self.repo, "rev-parse", "HEAD")
        with patch("pkgmgr.actions.release.workflow.confirm_proceed_release", confirm):
            code, out = self.pkgmgr("release", "patch", "-m", "Fix", typed="y\n")

        self.assertEqual(code, 1, out)
        self.assertIn("The next version is v0.0.2 by now, not v0.0.1", out)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        self.assertEqual(self._tip(self.canonical, NEXT), "")
        self.assertEqual(self.uploads, [])

    def test_a_tag_that_came_with_other_commits_does_not_count(self) -> None:
        self._elsewhere("v5.0.0")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertNotEqual(self._tip(self.canonical, TAG), "")

    def test_a_version_that_is_here_already_is_left_out(self) -> None:
        kept = self._elsewhere("v0.0.1")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertNotEqual(self._tip(self.canonical, NEXT), "")
        self.assertEqual(self._tip(self.repo, TAG), kept)

    def test_retry_names_the_version_of_this_branch(self) -> None:
        hook = self.refuse(TAG, self.canonical)
        code, out = self.pkgmgr(*FIX)
        self.assertEqual(code, 1, out)
        hook.unlink()
        self._elsewhere("v0.0.2")
        git(self.repo, "merge", "-q", "-m", "theirs", "v0.0.2")

        code, out = self.pkgmgr("release", "patch", "--retry")

        self.assertEqual(code, 1, out)
        self.assertIn("refs/tags/v0.0.1", out)
        self.assertNotIn("v0.0.2", out)
        self.assertIn(f"{git(self.repo, 'rev-parse', '--short', 'v0.0.1^0')} by t", out)

    def test_a_name_that_is_no_text_is_refused_with_a_reason(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        for place in (self.canonical, self.repo):
            with self.subTest(place=place):
                git(place, "update-ref", f"refs/tags/{LATIN}", self.init)

                code, out = self.pkgmgr(*FIX)

                self.assertEqual(code, 1, out)
                self.assertIn("no UTF-8", out)
                self.assertEqual(self._tip(self.canonical, TAG), "")
                self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
                self.assertEqual(git(self.repo, "status", "--porcelain"), "")
                git(place, "update-ref", "-d", f"refs/tags/{LATIN}")

    def test_such_a_name_after_the_push_does_not_stop_the_upload(self) -> None:
        hook = Path(self.canonical, "hooks", "post-update")
        hook.parent.mkdir(exist_ok=True)
        shutil.copy(ODD_TAG, hook)

        code, out = self.pkgmgr(*FIX)

        self.assertEqual((code, self.uploads), (0, ["feat"]), out)
        self.assertIn("The release itself is done", out)


if __name__ == "__main__":
    unittest.main()
