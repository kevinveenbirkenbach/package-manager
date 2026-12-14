from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.sweep import probes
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

    def test_a_refused_worktree_path_with_a_newline_keeps_the_run_going(
        self,
    ) -> None:
        git(self.repo, "checkout", "-b", "done")
        git(self.repo, "commit", "--allow-empty", "-m", "done")
        git(self.repo, "checkout", "main")
        git(self.repo, "merge", "--no-ff", "-m", "merge done", "done")
        git(self.repo, "push", "origin", "main")
        refused = os.path.join(self.root, "refused")
        git(self.root, "init", "-b", "trunk", refused)
        git(refused, "commit", "--allow-empty", "-m", "init")
        tree = os.path.join(self.root, "wt\nextra")
        git(refused, "worktree", "add", "-b", "wt", tree)

        with (
            patch.object(gc, "host_pid_namespace", return_value=True),
            patch.object(probes, "_process_cwds", return_value={}),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            code = gc.cleanup(
                [refused, self.repo],
                scope="local",
                apply=True,
                as_json=True,
                include=[tree, "done"],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )

        self.assertEqual(code, 2)
        self.assertEqual(git(self.repo, "branch", "--list", "done"), "")
        git(refused, "rev-parse", "--verify", "refs/heads/wt")


if __name__ == "__main__":
    unittest.main()
