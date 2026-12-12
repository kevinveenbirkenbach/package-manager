from __future__ import annotations

import os
import unittest
from types import SimpleNamespace

from pkgmgr.actions.branch import gc
from tests.support.git_sandbox import git, isolated_root, origin_and_repo


def _refused(root: str) -> SimpleNamespace:
    return SimpleNamespace(repo=root, refused="refused: no default")


class TestUnknownNamesOfARefusedRepository(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        _, self.repo = origin_and_repo(self.root)

    def unknown(self, *names: str) -> list[str]:
        return gc._unknown_names([_refused(self.repo)], list(names))

    def test_a_remote_named_with_a_slash_yields_the_branch_name(self) -> None:
        git(self.repo, "remote", "add", "team/fork", self.root)
        head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "update-ref", "refs/remotes/team/fork/topic", head)
        self.assertEqual(self.unknown("topic", "fork/topic"), ["fork/topic"])

    def test_a_worktree_path_is_a_known_name(self) -> None:
        tree = os.path.join(self.root, "wt")
        git(self.repo, "worktree", "add", "-b", "wt", tree)
        self.assertEqual(self.unknown(tree, "wt", "nope"), ["nope"])

    def test_an_unreadable_repository_may_hold_any_name(self) -> None:
        missing = os.path.join(self.root, "gone")
        self.assertEqual(gc._unknown_names([_refused(missing)], ["any"]), [])


if __name__ == "__main__":
    unittest.main()
