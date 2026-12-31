from __future__ import annotations

import os
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.release.git_ops import ensure_clean_and_synced
from pkgmgr.core.git.commands import tag_annotated
from tests.integration.release._case import TAG, TAGGED, PullRequestCase, git
from tests.support.gpg_sandbox import gpg_home, make_key, needs_gpg

LATEST = "refs/tags/latest^{commit}"


class FinishedCommitTests(PullRequestCase):
    def _tag_elsewhere(self) -> tuple[str, str]:
        """
        Returns:
            A commit with the prepared version and one more file, which has the tag
            of that version on the server and is not on main, and its tree.
        """
        self.merge_prepared()
        git(self.repo, "pull", "-q", "--ff-only")
        git(self.repo, "switch", "-q", "--detach")
        Path(self.repo, "more.txt").write_text("more", encoding="utf-8")
        git(self.repo, "add", "more.txt")
        self.commit()
        other = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "push", "-q", self.canonical, f"HEAD:{TAG}")
        git(self.repo, "switch", "-q", "main")
        return other, git(self.repo, "rev-parse", f"{other}^{{tree}}")

    def test_a_tag_outside_of_main_needs_its_tree_named(self) -> None:
        other, tree = self._tag_elsewhere()

        for options in ((), ("--preview",)):
            with self.subTest(options=options):
                git(self.repo, "fetch", "-q", "--tags")

                code, out = self.finish(*options)

                self.assertEqual((code, self.uploads), (1, []), out)
                self.assertIn(other, out)
                self.assertIn(f"--expect-tree {tree}", out)
                self.assertEqual(self._tip(self.canonical, LATEST), "")
                self.assertEqual(self._tip(self.mirror, TAG), "")

        _code, out = self.finish("--expect-tree", tree)

        self.assertEqual(self._tip(self.canonical, LATEST), other, out)
        self.assertEqual(self._tip(self.mirror, TAGGED), other)

    def _merge_beside_other_work(self, *versions: str, key: str = "") -> str:
        """
        Args:
            versions: the tags that this other work gets.
            key: the ID of the gpg key that signs it, "" for the usual one.

        Returns:
            The tested tip of the release branch. The main branch got other work
            before the merge, so no commit of its own has that tree.
        """
        self.assertEqual(self.prepare()[0], 0)
        self.commit()
        tested = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "switch", "-q", "main")
        self._commit("untested", None, "-S")
        if key:
            again = ("commit", "-q", "--amend", "--no-edit", f"-S{key}")
            git(self.repo, "-c", "gpg.format=openpgp", *again)
        for version in versions:
            tag_annotated(version, "fix", "HEAD", preview=False)
        merge = ("merge", "-q", "--no-ff", "-S", "-m", "Merge release", "feat")
        git(self.repo, *merge)
        git(self.canonical, "fetch", "-q", self.repo, "main:main")
        return tested

    def test_the_tested_tip_of_a_release_branch_gets_the_tag(self) -> None:
        tested = self._merge_beside_other_work()
        main = self._tip(self.canonical)
        tree = git(self.repo, "rev-parse", f"{tested}^{{tree}}")

        for _again in range(2):
            _code, out = self.finish("--expect-tree", tree)

            for server in (self.canonical, self.mirror):
                self.assertEqual(self._tip(server, TAGGED), tested, out)
            self.assertEqual(self._tip(self.canonical, LATEST), tested, out)
            self.assertEqual(self._tip(self.canonical), main)
            self.assertEqual(self.uploads, ["main"])

        self.assert_uploaded_again_from_the_tag()

    def _refused_without(self, lost: str, tested: str) -> str:
        """
        Args:
            lost: what the tested tip lacks.
            tested: that tip, for which --finish makes no tag.

        Returns:
            Its tree.
        """
        tree = git(self.repo, "rev-parse", f"{tested}^{{tree}}")

        code, out = self.finish("--expect-tree", tree)

        self.assertEqual(code, 1, out)
        self.assertIn(f"lacks {lost}", out)
        self.assert_not_released()
        return tree

    def test_a_tested_tip_that_lacks_a_version_of_main_gets_no_tag(self) -> None:
        self._refused_without("v0.0.0", self._merge_beside_other_work("v0.0.0"))

    def test_a_version_that_arrives_after_the_sync_counts(self) -> None:
        tested = self._merge_beside_other_work()

        def sync(preview: bool) -> None:
            ensure_clean_and_synced(preview=preview)
            late = ("tag", "-f", "-a", "-m", "fix", "v0.0.0", "main^1")
            git(self.canonical, *late)

        synced = patch("pkgmgr.actions.release.finish.ensure_clean_and_synced", sync)
        with synced:
            self._refused_without("v0.0.0", tested)

        self.assertEqual(self._tip(self.repo, "refs/tags/v0.0.0"), "")

    def test_a_version_that_only_the_checkout_has_does_not_count(self) -> None:
        tested = self._merge_beside_other_work()
        git(self.repo, "tag", "-a", "-m", "mine", "v0.0.0", "main^1")

        code, out = self.finish(
            "--expect-tree", git(self.repo, "rev-parse", f"{tested}^{{tree}}")
        )

        self.assertEqual(code, 0, out)
        self.assertEqual(self._tip(self.canonical, TAGGED), tested)
        self.assertEqual(self._tip(self.canonical, "refs/tags/v0.0.0"), "")

    def _gpg_key(self) -> str:
        keyring = gpg_home(self.addCleanup)
        environ = patch.dict(os.environ, {"GNUPGHOME": keyring})
        environ.start()
        self.addCleanup(environ.stop)
        return make_key(keyring, "owner")[0]

    @needs_gpg
    def test_a_lost_version_counts_without_the_pinned_signature(self) -> None:
        self.pinned = [self._gpg_key()]

        self._refused_without("v0.0.0", self._merge_beside_other_work("v0.0.0"))

    @needs_gpg
    def test_a_tested_tip_that_lacks_a_signed_state_of_main_gets_no_tag(self) -> None:
        self.pinned = [self._gpg_key()]
        tested = self._merge_beside_other_work(key=self.pinned[0])
        lost = git(self.repo, "rev-parse", "--short=10", "HEAD^1")
        tree = self._refused_without(lost, tested)
        self.pinned = []

        self.finish("--expect-tree", tree)

        self.assertEqual(self._tip(self.canonical, TAGGED), tested)

    def test_a_commit_inside_a_release_branch_gets_no_tag(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        self.commit()
        inside = git(self.repo, "rev-parse", "HEAD^{tree}")
        self._commit("repair", None, "-S")
        self.merge()

        code, out = self.finish("--expect-tree", inside)

        self.assertEqual(code, 1, out)
        self.assertIn("unaudited", out)
        self.assert_not_released()

    def _tag_followed_by(self, theirs: tuple[str, ...]) -> Callable[..., None]:
        def tag(*args: object, **kwargs: object) -> None:
            tag_annotated(*args, **kwargs)
            git(self.repo, *theirs)

        return tag

    def test_only_the_main_that_was_compared_is_pushed(self) -> None:
        self.merge_prepared()
        Path(self.canonical, "hooks", "update").unlink()
        main = self._tip(self.canonical)
        for theirs in (
            ("commit", "-q", "-S", "--allow-empty", "-m", "unfinished"),
            ("switch", "-q", "-c", "private"),
        ):
            with (
                self.subTest(theirs=theirs),
                patch(
                    "pkgmgr.actions.release.finish.tag_annotated",
                    self._tag_followed_by(theirs),
                ),
            ):
                code, out = self.finish()

                self.assertEqual((code, self.uploads), (1, []), out)
                self.assertIn("nothing was pushed", out)
                for server in (self.canonical, self.mirror):
                    self.assertEqual(self._tip(server, TAG), "")
                    self.assertEqual(self._tip(server, "refs/heads/private"), "")
                self.assertEqual(self._tip(self.canonical), main)
                git(self.repo, "switch", "-q", "main")
                git(self.repo, "reset", "-q", "--keep", main)
                git(self.repo, "tag", "-d", "v0.0.1")


if __name__ == "__main__":
    unittest.main()
