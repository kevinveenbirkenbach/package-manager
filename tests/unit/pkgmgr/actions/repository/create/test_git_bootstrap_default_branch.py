from __future__ import annotations

import contextlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.create import create_repo
from pkgmgr.actions.repository.create.git_bootstrap import GitBootstrapper
from pkgmgr.actions.repository.create.marker import MARKER
from pkgmgr.actions.repository.create.mirrors import MirrorBootstrapper
from pkgmgr.actions.repository.create.templates import TemplateRenderer
from pkgmgr.core.git.commands import (
    GitCommitError,
    GitPushUpstreamError,
)
from tests.support.git_sandbox import git as sandbox_git


def _commit(cwd: Path, message: str) -> None:
    sandbox_git(
        cwd,
        "commit",
        "-q",
        "-m",
        message,
    )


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


class TestCheckedOutBranchGuard(unittest.TestCase):
    def test_no_main_yet_renames_the_checked_out_branch_to_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            sandbox_git(repo, "init", "-q", "-b", "trunk")
            (repo / "a.txt").write_text("x\n", encoding="utf-8")
            sandbox_git(repo, "add", "-A")
            _commit(repo, "init")

            with patch(
                "pkgmgr.actions.repository.create.git_bootstrap.push_upstream"
            ) as push_upstream:
                pushed = GitBootstrapper().push_default_branch(str(repo), preview=False)

            self.assertTrue(pushed)
            self.assertEqual(
                sandbox_git(repo, "symbolic-ref", "--short", "HEAD"), "main"
            )
            push_upstream.assert_called_once_with(
                "origin", "main", cwd=str(repo), preview=False
            )

    def test_another_branch_checked_out_with_main_refused_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            sandbox_git(repo, "init", "-q", "-b", "main")
            (repo / "a.txt").write_text("x\n", encoding="utf-8")
            sandbox_git(repo, "add", "-A")
            _commit(repo, "init")
            main_tip = sandbox_git(repo, "rev-parse", "main")
            sandbox_git(repo, "checkout", "-q", "-b", "feature")
            (repo / "b.txt").write_text("y\n", encoding="utf-8")
            sandbox_git(repo, "add", "-A")
            _commit(repo, "feature")
            feature_tip = sandbox_git(repo, "rev-parse", "feature")

            with (
                patch(
                    "pkgmgr.actions.repository.create.git_bootstrap.branch_move"
                ) as branch_move,
                patch(
                    "pkgmgr.actions.repository.create.git_bootstrap.push_upstream"
                ) as push_upstream,
                self.assertRaises(SystemExit) as raised,
            ):
                GitBootstrapper().push_default_branch(str(repo), preview=False)

            self.assertIn("feature", str(raised.exception.code))
            branch_move.assert_not_called()
            push_upstream.assert_not_called()
            self.assertEqual(
                sandbox_git(repo, "symbolic-ref", "--short", "HEAD"), "feature"
            )
            self.assertEqual(sandbox_git(repo, "rev-parse", "main"), main_tip)
            self.assertEqual(sandbox_git(repo, "rev-parse", "feature"), feature_tip)

    def test_resume_after_a_failed_push_keeps_both_branch_commits(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repos_base = tmp_path / "Repositories"
            user_cfg = tmp_path / "user.yml"
            bin_dir = tmp_path / "bin"
            bin_dir.mkdir()
            tpl_dir = tmp_path / "tpl"
            tpl_dir.mkdir()
            (tpl_dir / "README.md.j2").write_text(
                "# {{ repository }}\n", encoding="utf-8"
            )
            config = {
                "directories": {"repositories": str(repos_base)},
                "repositories": [],
            }
            env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "Test Author",
                "GIT_AUTHOR_EMAIL": "author@example.invalid",
                "GIT_COMMITTER_NAME": "Test Author",
                "GIT_COMMITTER_EMAIL": "author@example.invalid",
            }
            with contextlib.ExitStack() as stack:
                stack.enter_context(
                    patch(
                        "pkgmgr.actions.repository.create.git_bootstrap.push_upstream",
                        side_effect=GitPushUpstreamError("boom"),
                    )
                )
                stack.enter_context(
                    patch.object(
                        TemplateRenderer,
                        "_resolve_templates_dir",
                        return_value=str(tpl_dir),
                    )
                )
                stack.enter_context(patch.object(MirrorBootstrapper, "write_defaults"))
                stack.enter_context(patch.object(MirrorBootstrapper, "setup"))
                stack.enter_context(
                    patch(
                        "pkgmgr.actions.repository.create.service.get_config_value",
                        return_value=None,
                    )
                )
                stack.enter_context(patch.dict(os.environ, env, clear=False))

                create_repo(
                    "github.com/acme/repo",
                    config,
                    str(user_cfg),
                    str(bin_dir),
                    remote=True,
                    preview=False,
                )
                target = repos_base / "github.com" / "acme" / "repo"
                self.assertTrue((target / MARKER).exists())
                (target / "main.txt").write_text("m\n", encoding="utf-8")
                sandbox_git(target, "add", "-A")
                _commit(target, "main work")
                main_tip = sandbox_git(target, "rev-parse", "main")
                sandbox_git(target, "checkout", "-q", "-b", "feature")
                (target / "feature.txt").write_text("f\n", encoding="utf-8")
                sandbox_git(target, "add", "-A")
                _commit(target, "feature work")
                feature_tip = sandbox_git(target, "rev-parse", "feature")

                with self.assertRaises(SystemExit) as raised:
                    create_repo(
                        "github.com/acme/repo",
                        config,
                        str(user_cfg),
                        str(bin_dir),
                        remote=True,
                        preview=False,
                    )

                self.assertIn("feature", str(raised.exception.code))
                self.assertEqual(sandbox_git(target, "rev-parse", "main"), main_tip)
                self.assertEqual(
                    sandbox_git(target, "rev-parse", "feature"), feature_tip
                )
                self.assertEqual(sandbox_git(target, "rev-parse", "HEAD"), feature_tip)
                self.assertEqual(sandbox_git(target, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
