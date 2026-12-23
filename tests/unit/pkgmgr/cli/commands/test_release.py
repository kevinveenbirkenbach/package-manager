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
import os
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from typing import Callable
from unittest.mock import ANY, call, patch

from pkgmgr.actions.mirror.io import MirrorsFileError
from pkgmgr.actions.publish import PublishError
from pkgmgr.actions.release import ReleaseCancelledError, ReleaseOptions
from pkgmgr.core.git.errors import GitRunError
from tests.support.cli import context_of, run_cli
from tests.support.git_sandbox import isolated_root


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
    @patch("pkgmgr.cli.commands.release.get_repo_identifier")
    @patch("pkgmgr.cli.commands.release.os.chdir")
    @patch("pkgmgr.cli.commands.release.os.getcwd", return_value="/cwd")
    def test_release_with_close_and_message(
        self,
        mock_getcwd,
        mock_chdir,
        mock_get_repo_identifier,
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

        repo = {"name": "dummy-repo", "directory": "/repos/dummy"}
        selected = [repo]
        ctx = self._make_ctx(selected)

        mock_get_repo_identifier.return_value = "dummy-id"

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
            ),
            ANY,
        )

    @patch("pkgmgr.cli.commands.release.os.path.isdir", return_value=True)
    @patch("pkgmgr.cli.commands.release.run_release")
    @patch("pkgmgr.cli.commands.release.get_repo_identifier")
    @patch("pkgmgr.cli.commands.release.os.chdir")
    @patch("pkgmgr.cli.commands.release.os.getcwd", return_value="/cwd")
    def test_release_preview_mode(
        self,
        mock_getcwd,
        mock_chdir,
        mock_get_repo_identifier,
        mock_run_release,
        mock_isdir,
    ) -> None:
        """
        In preview mode, the handler should pass preview=True to the
        release helper and force=False by default.
        """
        from pkgmgr.cli.commands.release import handle_release

        repo = {"name": "dummy-repo", "directory": "/repos/dummy"}
        selected = [repo]
        ctx = self._make_ctx(selected)

        mock_get_repo_identifier.return_value = "dummy-id"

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
            ),
            ANY,
        )

    @patch("pkgmgr.cli.commands.release.run_release")
    @patch("pkgmgr.cli.commands.release.get_repo_identifier")
    def test_release_list_mode_does_not_invoke_helper(
        self,
        mock_get_repo_identifier,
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


class ReleaseOutcomeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.repos = [
            {"provider": "github.com", "account": "acme", "repository": name}
            for name in ("one", "two", "absent")
        ]
        for name in ("one", "two"):
            os.makedirs(os.path.join(self.root, "github.com", "acme", name))
        self.stopped = self.offline = ""
        self.reason: Exception = ReleaseCancelledError()
        self.failure: Exception = PublishError("no network")
        self.released: list[str] = []
        self.published: list[str] = []
        for name, action in (
            ("run_release", self._release),
            ("run_publish", self._publish),
        ):
            stub = patch(f"pkgmgr.cli.commands.release.{name}", action)
            stub.start()
            self.addCleanup(stub.stop)

    def _release(
        self, _options: ReleaseOptions, publish: Callable[[], None] | None
    ) -> None:
        name = os.path.basename(os.getcwd())
        if name == self.stopped:
            raise self.reason
        self.released.append(name)
        if publish:
            publish()

    def _publish(self, repo: dict, **_settings) -> None:
        if repo["repository"] == self.offline:
            raise self.failure
        self.published.append(repo["repository"])

    def _run(self, *argv: str) -> tuple[int, str, str]:
        ctx = context_of(self.repos, self.root, self.root)
        return run_cli(["release", *argv], ctx)

    def test_a_declined_or_failed_release_stops_only_its_own_repository(self) -> None:
        self.stopped = "one"
        for kind in (ReleaseCancelledError, RuntimeError, GitRunError):
            with self.subTest(kind=kind.__name__):
                self.released, self.published = [], []
                self.reason = kind("nothing was changed")

                code, _, err = self._run("patch", "one", "two")

                self.assertEqual(code, 1)
                self.assertIn("one: nothing was changed", err)
                self.assertEqual(self.released, ["two"])
                self.assertEqual(self.published, ["two"])

    def test_a_release_without_its_upload_says_how_to_repeat_that(self) -> None:
        self.offline = "one"
        checkout = os.path.join(self.root, "github.com", "acme", "one")
        for kind in (PublishError, GitRunError, MirrorsFileError):
            with self.subTest(kind=kind.__name__):
                self.released, self.published = [], []
                self.failure = kind("no network")

                code, _, err = self._run("patch", "one", "two")

                self.assertEqual((code, self.released), (1, ["one", "two"]))
                self.assertEqual(self.published, ["two"])
                for part in ("is done", f"'pkgmgr publish' in {checkout}", "network"):
                    self.assertIn(part, err)

    def test_a_missing_checkout_fails_only_when_it_is_named(self) -> None:
        self.assertEqual(self._run("patch", "absent", "one")[0], 1)
        self.assertEqual(self._run("patch", "--all")[0], 0)

        self.assertEqual(self.published, ["one", "one", "two"])

    def test_an_unusable_mirrors_file_stops_only_its_own_repository(self) -> None:
        mirrors = os.path.join(self.root, "github.com", "acme", "one", "MIRRORS")
        for lines in (
            ("pypi https://pypi.org/project/a/", "pypi https://pypi.org/project/a/"),
            ("https://pypi.org/project/a/", "https://test.pypi.org/project/a/"),
        ):
            with self.subTest(lines=lines):
                self.released.clear()
                with open(mirrors, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(lines))

                code, _, err = self._run("patch", "one", "two")

                self.assertEqual((code, self.released), (1, ["two"]))
                self.assertIn(mirrors, err)

        self.assertEqual(self._run("patch", "one", "--no-publish")[0], 0)

    def test_a_retry_says_that_it_closes_no_branch(self) -> None:
        code, out, _ = self._run("--retry", "--close", "--string", "one")

        self.assertEqual((code, self.released), (0, ["one"]))
        self.assertIn("Ignoring --close", out)

    def test_a_release_without_its_type_fails(self) -> None:
        self.assertEqual(self._run("--all")[0], 1)

        self.assertEqual(self.released, [])

    def test_a_prepared_version_needs_no_type(self) -> None:
        self.assertEqual(self._run("--finish", "--string", "one")[0], 0)
        code, out, _ = self._run("patch", "one", "--finish")

        self.assertEqual((code, self.released), (0, ["one", "one"]))
        self.assertIn("Ignoring release_type 'patch'", out)

    def test_options_that_do_not_fit_together_release_nothing(self) -> None:
        for options in (
            "--prepare --close",
            "--prepare --expect-tree 0",
            "--prepare --finish",
            "--finish --close",
            "--finish --message Fix",
            "--finish --retry",
        ):
            with self.subTest(options=options):
                self.assertEqual(self._run("patch", "one", *options.split())[0], 2)

        self.assertEqual(self.released, [])


if __name__ == "__main__":
    unittest.main()
