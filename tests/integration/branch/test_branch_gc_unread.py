from __future__ import annotations

import io
import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.gc_forge import ForgeFacts
from pkgmgr.actions.branch.sweep import classify, probes
from pkgmgr.actions.branch.sweep.holds import losses
from pkgmgr.actions.branch.sweep.probes import list_compose_containers
from pkgmgr.core.git.errors import GitRunError
from tests.integration.branch.test_branch_gc_losses import LossFixture
from tests.support.git_sandbox import git


class TestUnread(LossFixture, unittest.TestCase):
    def _break_index(self, tree: str) -> None:
        index = git(tree, "rev-parse", "--absolute-git-dir") + "/index"
        with open(index, "w", encoding="utf-8") as fh:
            fh.write("broken")

    def _cleanup(self, *branches: str, **changed) -> int:
        settings = {
            "scope": "all",
            "apply": True,
            "as_json": False,
            "include": [*branches],
            "exclude": [],
            "merged_into": [],
            "sizes": False,
            "min_age": None,
            "hooks": {},
            **changed,
        }
        with (
            self._host({}),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            return gc.cleanup([self.repo], **settings)

    def _with_docker(self, failure: Exception, apply: bool) -> int:
        with (
            patch.object(probes, "list_compose_containers", list_compose_containers),
            patch.object(probes, "_docker", side_effect=failure),
        ):
            return self._cleanup(apply=apply)

    def test_a_failed_fetch_fails_the_run_but_not_the_plan(self) -> None:
        git(self.repo, "remote", "set-url", "origin", os.path.join(self.root, "gone"))

        self.assertEqual(self._cleanup(apply=False), 0)
        self.assertEqual(self._cleanup(), 1)
        self.assertTrue(os.path.isdir(self.merged_wt))

    def test_docker_that_does_not_answer_fails_the_run_after_the_rest(self) -> None:
        silent = subprocess.CalledProcessError(1, ["docker", "ps"], "", "no daemon")

        self.assertEqual(self._with_docker(silent, apply=False), 0)
        self.assertEqual(self._with_docker(silent, apply=True), 1)
        self.assertTrue(os.path.isdir(self.merged_wt))
        self.assertEqual(git(self.repo, "branch", "--list", "squashed"), "")

    def test_a_host_without_docker_is_no_failure(self) -> None:
        missing = FileNotFoundError("docker")

        self.assertEqual(self._with_docker(missing, apply=True), 0)
        self.assertFalse(os.path.exists(self.merged_wt))

    def test_only_a_chosen_item_counts(self) -> None:
        real_git = classify._git

        def timing_out(args: list[str], cwd: str) -> str:
            if args[0] == "cherry" and self.squashed_sha in args:
                raise GitRunError("git cherry timed out after 60 s")
            return real_git(args, cwd)

        with patch.object(classify, "_git", side_effect=timing_out):
            self.assertEqual(self._cleanup("merged"), 0)
            self.assertEqual(self._cleanup("squashed"), 1)

        self.assertFalse(os.path.exists(self.merged_wt))
        self.assertNotEqual(git(self.repo, "branch", "--list", "squashed"), "")

    def test_an_unreadable_mount_table_fails_the_run(self) -> None:
        with patch.object(losses, "MOUNTINFO", os.path.join(self.root, "none")):
            self.assertEqual(self._cleanup("merged"), 1)

        self.assertTrue(os.path.isdir(self.merged_wt))

    def test_a_worktree_only_fails_a_run_that_could_have_taken_it(self) -> None:
        self._break_index(self.merged_wt)

        self.assertEqual(self._cleanup("merged", scope="branch"), 0)
        self.assertEqual(self._cleanup("merged"), 1)
        self.assertTrue(os.path.isdir(self.merged_wt))

    def test_a_purge_that_took_what_nobody_could_read_succeeds(self) -> None:
        self._break_index(self.dirty_wt)

        said = self._purge("dirty", "y")

        self.assertIn("status failed", said)
        self.assertEqual(self.exit_code, 0)
        self.assertFalse(os.path.exists(self.dirty_wt))

    def test_a_forge_that_did_not_answer_is_no_failure(self) -> None:
        self.forge = ForgeFacts(unavailable="no GitHub token")

        self.assertEqual(self._cleanup(), 0)


if __name__ == "__main__":
    unittest.main()
