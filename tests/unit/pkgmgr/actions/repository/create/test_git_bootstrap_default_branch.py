from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.create.git_bootstrap import GitBootstrapper
from pkgmgr.actions.repository.create.marker import MARKER
from pkgmgr.core.git.commands import GitCommitError, GitPushUpstreamError


class TestGitBootstrapperDefaultBranch(unittest.TestCase):
    def test_init_repo_uses_main_as_initial_branch(self):
        with (
            tempfile.TemporaryDirectory() as repo,
            patch("pkgmgr.actions.repository.create.git_bootstrap.init") as init,
            patch("pkgmgr.actions.repository.create.git_bootstrap.add_all"),
            patch("pkgmgr.actions.repository.create.git_bootstrap.commit"),
        ):
            GitBootstrapper().init_repo(repo, preview=False)

        init.assert_called_once_with(initial_branch="main", cwd=repo, preview=False)

    def test_the_create_marker_stays_out_of_the_initial_commit(self):
        with tempfile.TemporaryDirectory() as repo:
            Path(repo, MARKER).touch()
            Path(repo, "README.md").write_text("x\n", encoding="utf-8")
            with patch("pkgmgr.actions.repository.create.git_bootstrap.commit"):
                GitBootstrapper().init_repo(repo, preview=False)
                GitBootstrapper().init_repo(repo, preview=False)
            staged = subprocess.run(
                ["git", "ls-files"],
                cwd=repo,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.split()

        self.assertEqual(staged, ["README.md"])

    def test_a_failed_commit_reports_staged_changes_left_behind(self):
        failing = patch(
            "pkgmgr.actions.repository.create.git_bootstrap.commit",
            side_effect=GitCommitError("hook refused"),
        )
        with tempfile.TemporaryDirectory() as repo:
            Path(repo, MARKER).touch()
            with failing:
                no_commit_yet = GitBootstrapper().init_repo(repo, preview=False)
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
                + ["-c", "commit.gpgsign=false", "commit", "-q"]
                + ["--allow-empty", "-m", "c"],
                cwd=repo,
                check=True,
            )
            with failing:
                committed_retry = GitBootstrapper().init_repo(repo, preview=False)
            Path(repo, "README.md").write_text("x\n", encoding="utf-8")
            with failing:
                pending = GitBootstrapper().init_repo(repo, preview=False)

        self.assertFalse(no_commit_yet)
        self.assertTrue(committed_retry)
        self.assertFalse(pending)

    def test_push_default_branch_pushes_main(self):
        with (
            patch(
                "pkgmgr.actions.repository.create.git_bootstrap.branch_move"
            ) as branch_move,
            patch(
                "pkgmgr.actions.repository.create.git_bootstrap.push_upstream"
            ) as push_upstream,
        ):
            GitBootstrapper().push_default_branch("/repo", preview=False)

        branch_move.assert_called_once_with("main", cwd="/repo", preview=False)
        push_upstream.assert_called_once_with(
            "origin", "main", cwd="/repo", preview=False
        )

    def test_failed_push_does_not_fall_back_to_master(self):
        with (
            patch(
                "pkgmgr.actions.repository.create.git_bootstrap.branch_move"
            ) as branch_move,
            patch(
                "pkgmgr.actions.repository.create.git_bootstrap.push_upstream",
                side_effect=GitPushUpstreamError("boom"),
            ) as push_upstream,
        ):
            pushed = GitBootstrapper().push_default_branch("/repo", preview=False)

        self.assertFalse(pushed)
        self.assertEqual(
            [call.args[0] for call in branch_move.call_args_list], ["main"]
        )
        self.assertEqual(
            [call.args[1] for call in push_upstream.call_args_list], ["main"]
        )


if __name__ == "__main__":
    unittest.main()
