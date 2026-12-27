from __future__ import annotations

import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.git.commands import tag_annotated
from tests.integration.release._case import TAG, TAGGED, PullRequestCase, git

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
