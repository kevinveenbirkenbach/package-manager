from __future__ import annotations

import re
import shlex
import unittest
from unittest.mock import patch

from pkgmgr.actions.publish import PublishError
from tests.integration.release._case import TAG, PullRequestCase, git

MINE = "v9.0.0"
MINE_THERE = f"refs/tags/{MINE}"
RELEASE = ("release", "patch", "-m", "Fix", "--force")


class TwoVersionsTests(PullRequestCase):
    """A commit with the tag of its release and a higher one of the user."""

    def setUp(self) -> None:
        super().setUp()
        self.versions: list[str] = []
        upload = patch(
            "pkgmgr.actions.publish.workflow._upload",
            side_effect=lambda _target, tag, *_rest: self.versions.append(tag),
        )
        upload.start()
        self.addCleanup(upload.stop)

    def _tag_each_commit(self) -> None:
        git(self.repo, "config", "commit.gpgSign", "true")
        self.hook("post-commit", f"git tag {MINE}")

    def _refused(self, *options: str) -> str:
        hook = self.refuse(f"refs/heads/{self.branch()}", self.canonical)
        code, out = self.pkgmgr(*RELEASE, *options)
        self.assertEqual(code, 1, out)
        hook.unlink()
        return out

    def _assert_only_the_release_is_out(self, out: str) -> None:
        there = (self._tip(self.canonical, TAG), self._tip(self.canonical, MINE_THERE))
        self.assertEqual(there, (self._tip(self.repo, TAG), ""), out)
        self.assertEqual(self.versions, ["v0.0.1"], out)

    def _go_on(self, out: str) -> None:
        for command in re.findall(r"'(pkgmgr [^']*)'", out):
            code, printed = self.pkgmgr(*shlex.split(command)[1:])
            self.assertEqual(code, 0, printed)

    def test_a_retry_takes_the_version_of_the_commit(self) -> None:
        self._refused()
        git(self.repo, "tag", MINE)

        code, out = self.pkgmgr("release", "--retry")

        self.assertEqual(code, 0, out)
        self.assertIn(f"v0.0.1, {MINE}", out)
        self._assert_only_the_release_is_out(out)

    def test_a_retry_after_a_merge_takes_the_version_of_the_commit(self) -> None:
        self.merge_prepared()
        self.assertEqual(self.finish("--no-publish")[0], 0)
        git(self.repo, "tag", MINE)

        code, out = self.pkgmgr("release", "--retry")

        self.assertEqual(code, 0, out)
        self._assert_only_the_release_is_out(out)

    def test_a_retry_takes_the_version_that_is_named(self) -> None:
        self._commit("work", None, "-S")
        git(self.repo, "tag", "v0.0.1")
        git(self.repo, "tag", MINE)

        code, out = self.pkgmgr("release", "--retry", "--release", "v1.0.0")

        self.assertEqual((code, self._tip(self.canonical, TAG)), (1, ""), out)
        self.assertIn("v1.0.0 is no version tag of the commit", out)

        code, out = self.pkgmgr("release", "--retry", "--release", "v0.0.1")

        self.assertEqual(code, 0, out)
        self._assert_only_the_release_is_out(out)

    def test_only_a_retry_takes_a_named_version(self) -> None:
        for stage in ("patch", "--finish"):
            with self.subTest(stage=stage):
                code, out = self.pkgmgr("release", stage, "--release", "v0.0.1")

                self.assertEqual(code, 2, out)
                self.assertIn("--release", out)

    def test_the_commands_after_a_refused_push_name_the_version(self) -> None:
        self._tag_each_commit()
        out = self._refused()

        self._go_on(out)

        self._assert_only_the_release_is_out(out)

    def test_the_command_after_a_failed_upload_names_the_version(self) -> None:
        self._tag_each_commit()
        refused = PublishError("no network")
        with patch("pkgmgr.actions.publish.workflow._upload", side_effect=refused):
            code, out = self.pkgmgr(*RELEASE)
        self.assertEqual(code, 1, out)

        self._go_on(out)

        self._assert_only_the_release_is_out(out)

    def test_the_commands_for_an_earlier_commit_name_its_version(self) -> None:
        self._refused()
        git(self.repo, "tag", MINE)
        self._commit("later", None, "-S")

        _, out = self.pkgmgr("release", "--retry")

        self.assertEqual(self.run_printed(out), 0, out)
        git(self.repo, "switch", "-q", "--detach", "v0.0.1")
        self._go_on(out.partition("still missing")[2])
        self._assert_only_the_release_is_out(out)


if __name__ == "__main__":
    unittest.main()
