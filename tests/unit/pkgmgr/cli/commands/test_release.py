"""
Unit tests for pkgmgr.cli.commands.release.

These tests focus on the wiring layer:
  - Argument handling for the release command as defined by the
    top-level parser (cli.parser.create_parser).
  - Correct invocation of pkgmgr.actions.release.release(...) for the
    selected repositories.
  - Behaviour of --preview, --list, --close, and -f/--force.
"""

from __future__ import annotations

import argparse
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import call, patch

from pkgmgr.actions.release import ReleaseOptions
from pkgmgr.core.git.errors import GitNotRepositoryError


class TestReleaseCommand(unittest.TestCase):
    """
    Tests for the `pkgmgr release` CLI wiring.
    """

    def _make_ctx(self, all_repos: list[dict]) -> SimpleNamespace:
        """
        Create a minimal CLIContext-like object for tests.

        Only the attributes that handle_release() uses are provided.
        """
        return SimpleNamespace(
            config_merged={},
            repositories_base_dir="/base/dir",
            all_repositories=all_repos,
            binaries_dir="/bin",
            user_config_path="/tmp/config.yaml",
        )

    def _parse_release_args(self, argv: list[str]) -> argparse.Namespace:
        """
        Build a real top-level parser and parse the given argv list
        to obtain the Namespace for the `release` command.
        """
        from pkgmgr.cli.parser import create_parser

        parser = create_parser("test parser")
        args = parser.parse_args(argv)
        self.assertEqual(args.command, "release")
        return args

    @patch("pkgmgr.cli.commands.release.os.path.isdir", return_value=True)
    @patch("pkgmgr.cli.commands.release.run_release")
    @patch("pkgmgr.cli.commands.release.get_repo_dir")
    @patch("pkgmgr.cli.commands.release.get_repo_identifier")
    @patch("pkgmgr.cli.commands.release.os.chdir")
    @patch("pkgmgr.cli.commands.release.os.getcwd", return_value="/cwd")
    def test_release_with_close_and_message(
        self,
        mock_getcwd,
        mock_chdir,
        mock_get_repo_identifier,
        mock_get_repo_dir,
        mock_run_release,
        mock_isdir,
    ) -> None:
        """
        The release handler should call pkgmgr.actions.release.release() with:
          - release_type (e.g. minor)
          - provided message
          - preview flag
          - force flag
          - close flag

        It must change into the repository directory and then back.
        """
        from pkgmgr.cli.commands.release import handle_release

        repo = {"name": "dummy-repo"}
        selected = [repo]
        ctx = self._make_ctx(selected)

        mock_get_repo_identifier.return_value = "dummy-id"
        mock_get_repo_dir.return_value = "/repos/dummy"

        argv = [
            "release",
            "minor",
            "dummy-id",
            "-m",
            "Close branch after minor release",
            "--close",
            "-f",
        ]
        args = self._parse_release_args(argv)

        handle_release(args, ctx, selected)

        # We should have changed into the repo dir and then back.
        mock_chdir.assert_has_calls([call("/repos/dummy"), call("/cwd")])

        # And run_release should be invoked once with the expected parameters.
        mock_run_release.assert_called_once_with(
            ReleaseOptions(
                pyproject_path="pyproject.toml",
                changelog_path="CHANGELOG.md",
                release_type="minor",
                message="Close branch after minor release",
                preview=False,
                force=True,
                close=True,
                retry=False,
                expect_tree=None,
            )
        )

    @patch("pkgmgr.cli.commands.release.os.path.isdir", return_value=True)
    @patch("pkgmgr.cli.commands.release.run_release")
    @patch("pkgmgr.cli.commands.release.get_repo_dir")
    @patch("pkgmgr.cli.commands.release.get_repo_identifier")
    @patch("pkgmgr.cli.commands.release.os.chdir")
    @patch("pkgmgr.cli.commands.release.os.getcwd", return_value="/cwd")
    def test_release_preview_mode(
        self,
        mock_getcwd,
        mock_chdir,
        mock_get_repo_identifier,
        mock_get_repo_dir,
        mock_run_release,
        mock_isdir,
    ) -> None:
        """
        In preview mode, the handler should pass preview=True to the
        release helper and force=False by default.
        """
        from pkgmgr.cli.commands.release import handle_release

        repo = {"name": "dummy-repo"}
        selected = [repo]
        ctx = self._make_ctx(selected)

        mock_get_repo_identifier.return_value = "dummy-id"
        mock_get_repo_dir.return_value = "/repos/dummy"

        argv = [
            "release",
            "patch",
            "dummy-id",
            "--preview",
            "--expect-tree",
            "4b825dc642cb6eb9a060e54bf8d69288fbee4904",
        ]
        args = self._parse_release_args(argv)

        handle_release(args, ctx, selected)

        mock_run_release.assert_called_once_with(
            ReleaseOptions(
                pyproject_path="pyproject.toml",
                changelog_path="CHANGELOG.md",
                release_type="patch",
                message=None,
                preview=True,
                force=False,
                close=False,
                retry=False,
                expect_tree="4b825dc642cb6eb9a060e54bf8d69288fbee4904",
            )
        )

    @patch("pkgmgr.cli.commands.release.run_release")
    @patch("pkgmgr.cli.commands.release.get_repo_dir")
    @patch("pkgmgr.cli.commands.release.get_repo_identifier")
    def test_release_list_mode_does_not_invoke_helper(
        self,
        mock_get_repo_identifier,
        mock_get_repo_dir,
        mock_run_release,
    ) -> None:
        """
        When --list is provided, the handler should print the list of affected
        repositories and must NOT invoke run_release().
        """
        from pkgmgr.cli.commands.release import handle_release

        repo1 = {"name": "repo-1"}
        repo2 = {"name": "repo-2"}
        selected = [repo1, repo2]
        ctx = self._make_ctx(selected)

        mock_get_repo_identifier.side_effect = ["id-1", "id-2"]

        argv = [
            "release",
            "major",
            "--list",
        ]
        args = self._parse_release_args(argv)

        handle_release(args, ctx, selected)

        mock_run_release.assert_not_called()
        self.assertEqual(
            mock_get_repo_identifier.call_args_list,
            [call(repo1, selected), call(repo2, selected)],
        )

    def _release_nothing(self, argv: list[str]) -> str:
        from pkgmgr.cli.commands.release import handle_release

        err = io.StringIO()
        with (
            patch("pkgmgr.cli.commands.release.run_release") as run_release,
            redirect_stderr(err),
            self.assertRaises(SystemExit) as exit_,
        ):
            handle_release(self._parse_release_args(argv), self._make_ctx([]), [])
        self.assertEqual(exit_.exception.code, 1)
        run_release.assert_not_called()
        return err.getvalue()

    def test_unmatched_identifier_fails_naming_it(self) -> None:
        self.assertIn(
            "media-library",
            self._release_nothing(["release", "patch", "media-library"]),
        )

    @patch("pkgmgr.cli.commands.release.os.getcwd", return_value="/repos/unknown")
    def test_unconfigured_current_directory_fails_naming_it(self, _getcwd) -> None:
        self.assertIn("/repos/unknown", self._release_nothing(["release", "patch"]))

    def _checkout(self, argv: list[str], toplevel_effect) -> list[dict]:
        from pkgmgr.cli.commands.release import _at_cwd_checkout

        repo = {"provider": "github.com", "account": "alice", "repository": "demo"}
        with patch("pkgmgr.cli.commands.release.run", side_effect=toplevel_effect):
            return _at_cwd_checkout(self._parse_release_args(argv), [repo])

    def test_without_a_selection_the_release_runs_in_the_current_checkout(self):
        released = self._checkout(["release", "patch"], ["/nested/clone"])

        self.assertEqual([repo["directory"] for repo in released], ["/nested/clone"])

    def test_a_directory_git_does_not_know_is_not_released_elsewhere(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as exit_:
            self._checkout(["release", "patch"], GitNotRepositoryError("dangling"))

        self.assertEqual(exit_.exception.code, 1)
        self.assertTrue(err.getvalue().strip())

    def test_an_identifier_releases_the_configured_checkout(self):
        released = self._checkout(
            ["release", "patch", "demo"], AssertionError("git must not be asked")
        )

        self.assertNotIn("directory", released[0])

    def _release(self, argv: list[str], run_release_effect=None):
        from pkgmgr.cli.commands.release import handle_release

        repo = {"provider": "github.com", "account": "alice", "repository": "demo"}
        out, err = io.StringIO(), io.StringIO()
        with (
            patch(
                "pkgmgr.cli.commands.release.run_release",
                side_effect=run_release_effect,
            ) as run_release,
            patch("pkgmgr.cli.commands.release.run_publish") as run_publish,
            patch("pkgmgr.cli.commands.release.os.path.isdir", return_value=True),
            patch("pkgmgr.cli.commands.release.os.chdir"),
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as exit_,
        ):
            handle_release(
                self._parse_release_args(argv), self._make_ctx([repo]), [repo]
            )
        return exit_.exception.code, run_release, run_publish, err.getvalue()

    def test_a_missing_release_type_is_a_usage_error(self) -> None:
        code, run_release, _publish, err = self._release(["release"])

        self.assertEqual(code, 2)
        run_release.assert_not_called()
        self.assertTrue(err.strip())

    def test_a_refused_release_names_the_repository_and_publishes_nothing(
        self,
    ) -> None:
        code, _release, run_publish, err = self._release(
            ["release", "patch"], RuntimeError("Tracked changes in app.py")
        )

        self.assertEqual(code, 1)
        run_publish.assert_not_called()
        self.assertIn("demo", err)
        self.assertIn("Tracked changes in app.py", err)


if __name__ == "__main__":
    unittest.main()
