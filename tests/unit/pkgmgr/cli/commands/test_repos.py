"""
Unit tests for pkgmgr.cli.commands.repos

We focus on the behaviour of:

  - _resolve_repository_directory(...)
  - handle_repos_command(...) for the "path" and "shell" commands

Goals:

  * "path" should:
      - print repo["directory"] if present
      - fall back to get_repo_dir(ctx.repositories_base_dir, repo) otherwise
      - fail on stderr with exit code 1 when no repository is selected

  * "shell" should:
      - resolve the directory via _resolve_repository_directory(...)
      - call run_command(...) with cwd set to the resolved directory
"""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from pkgmgr.cli.commands.repos import handle_repos_command
from pkgmgr.cli.context import CLIContext

Repository = dict[str, Any]


class TestReposCommand(unittest.TestCase):
    def _make_ctx(self, repositories: list[Repository]) -> CLIContext:
        """
        Helper to build a minimal CLIContext for tests.
        """
        return CLIContext(
            config_merged={},
            repositories_base_dir="/base/dir",
            all_repositories=repositories,
            binaries_dir="/bin/dir",
            user_config_path="~/.config/pkgmgr/config.yaml",
        )

    # ------------------------------------------------------------------
    # "path" command tests
    # ------------------------------------------------------------------

    def test_path_uses_explicit_directory_if_present(self) -> None:
        """
        When repository["directory"] is present, handle_repos_command("path")
        should print this value directly without calling get_repo_dir().
        """
        repos: list[Repository] = [
            {
                "provider": "github.com",
                "account": "kevinveenbirkenbach",
                "repository": "package-manager",
                "directory": "/custom/path/pkgmgr",
            }
        ]
        ctx = self._make_ctx(repos)

        args = SimpleNamespace(
            command="path",
            preview=False,
            list=False,
            system=False,
            extra_args=[],
        )

        buf = io.StringIO()

        with (
            patch("pkgmgr.cli.commands.repos.get_repo_dir") as mock_get_repo_dir,
            redirect_stdout(buf),
        ):
            handle_repos_command(args, ctx, selected=repos)

        output = buf.getvalue().strip().splitlines()
        self.assertIn("/custom/path/pkgmgr", output)
        mock_get_repo_dir.assert_not_called()

    def test_path_falls_back_to_get_repo_dir_if_directory_missing(self) -> None:
        """
        When repository["directory"] is missing, handle_repos_command("path")
        should call get_repo_dir(ctx.repositories_base_dir, repo) and print
        the returned value.
        """
        repos: list[Repository] = [
            {
                "provider": "github.com",
                "account": "kevinveenbirkenbach",
                "repository": "package-manager",
            }
        ]
        ctx = self._make_ctx(repos)

        args = SimpleNamespace(
            command="path",
            preview=False,
            list=False,
            system=False,
            extra_args=[],
        )

        buf = io.StringIO()

        with (
            patch(
                "pkgmgr.cli.commands.repos.get_repo_dir",
                return_value="/resolved/from/get_repo_dir",
            ) as mock_get_repo_dir,
            redirect_stdout(buf),
        ):
            handle_repos_command(args, ctx, selected=repos)

        output = buf.getvalue().strip().splitlines()
        self.assertIn("/resolved/from/get_repo_dir", output)
        mock_get_repo_dir.assert_called_once_with("/base/dir", repos[0])

    def test_path_with_no_selected_repos_fails_on_stderr(self) -> None:
        """
        When 'selected' is empty, 'path' prints nothing to stdout, which a
        script reads as the directory, and exits with code 1.
        """
        ctx = self._make_ctx(repositories=[])
        args = SimpleNamespace(
            command="path",
            preview=False,
            list=False,
            system=False,
            extra_args=[],
            identifiers=["missing"],
        )

        out, err = io.StringIO(), io.StringIO()
        with (
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as cm,
        ):
            handle_repos_command(args, ctx, selected=[])

        self.assertEqual(cm.exception.code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("missing", err.getvalue())

    def test_path_reports_an_unresolvable_directory_on_stderr(self) -> None:
        """
        A repository whose directory cannot be resolved is skipped with a
        warning on stderr, so stdout holds directories only.
        """
        repos: list[Repository] = [
            {"provider": "github.com", "account": "a", "repository": "broken"},
            {"provider": "github.com", "account": "a", "repository": "fine"},
        ]
        ctx = self._make_ctx(repos)
        args = SimpleNamespace(command="path", preview=False)

        out, err = io.StringIO(), io.StringIO()
        with (
            patch(
                "pkgmgr.cli.commands.repos.get_repo_dir",
                side_effect=[KeyError("directory"), "/resolved/fine"],
            ),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            handle_repos_command(args, ctx, selected=repos)

        self.assertEqual(out.getvalue().splitlines(), ["/resolved/fine"])
        self.assertIn("github.com/a/broken", err.getvalue())

    # ------------------------------------------------------------------
    # "shell" command tests
    # ------------------------------------------------------------------

    def test_shell_resolves_directory_and_calls_run_command(self) -> None:
        """
        'shell' should resolve the repository directory and pass it as cwd
        to run_command(), along with the full shell command string.
        """
        repos: list[Repository] = [
            {
                "provider": "github.com",
                "account": "kevinveenbirkenbach",
                "repository": "package-manager",
            }
        ]
        ctx = self._make_ctx(repos)

        args = SimpleNamespace(
            command="shell",
            preview=False,
            shell_command=["echo", "hello"],
        )

        with (
            tempfile.TemporaryDirectory() as working_copy,
            patch(
                "pkgmgr.cli.commands.repos.get_repo_dir",
                return_value=working_copy,
            ) as mock_get_repo_dir,
            patch("pkgmgr.cli.commands.repos.run_command") as mock_run_command,
        ):
            buf = io.StringIO()
            with redirect_stdout(buf):
                handle_repos_command(args, ctx, selected=repos)

        # _resolve_repository_directory should have called get_repo_dir
        mock_get_repo_dir.assert_called_once_with("/base/dir", repos[0])

        # run_command should be invoked with cwd set to the resolved path
        mock_run_command.assert_called_once()
        called_args, called_kwargs = mock_run_command.call_args

        self.assertEqual("echo hello", called_args[0])  # command string
        self.assertEqual(working_copy, called_kwargs["cwd"])
        self.assertFalse(called_kwargs["preview"])

    def test_shell_in_a_missing_directory_fails_and_runs_nothing(self) -> None:
        repos: list[Repository] = [
            {"provider": "github.com", "account": "alice", "repository": "demo"}
        ]
        args = SimpleNamespace(
            command="shell", preview=False, shell_command=["echo", "hello"]
        )
        missing = os.path.join(tempfile.gettempdir(), "pkgmgr-test-never-created")
        out, err = io.StringIO(), io.StringIO()
        with (
            patch("pkgmgr.cli.commands.repos.get_repo_dir", return_value=missing),
            patch("pkgmgr.cli.commands.repos.run_command") as mock_run_command,
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            handle_repos_command(args, self._make_ctx(repos), selected=repos)

        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertTrue(err.getvalue().strip())
        mock_run_command.assert_not_called()

    def test_shell_without_command_exits_with_error(self) -> None:
        """
        'shell' without -c/--command is a usage error: exit code 2, the
        message on stderr and nothing on stdout.
        """
        repos: list[Repository] = []
        ctx = self._make_ctx(repos)

        args = SimpleNamespace(
            command="shell",
            preview=False,
            shell_command=[],
        )

        out, err = io.StringIO(), io.StringIO()
        with (
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as cm,
        ):
            handle_repos_command(args, ctx, selected=repos)

        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertTrue(err.getvalue().strip())

    def test_shell_without_a_repository_runs_nothing_and_fails(self) -> None:
        """
        'shell' with a command and an empty selection runs nothing and
        exits with code 1 instead of reporting success.
        """
        ctx = self._make_ctx([])
        args = SimpleNamespace(
            command="shell",
            preview=False,
            shell_command=["true"],
            identifiers=[],
        )

        err = io.StringIO()
        with (
            patch("pkgmgr.cli.commands.repos.run_command") as mock_run_command,
            redirect_stderr(err),
            self.assertRaises(SystemExit) as cm,
        ):
            handle_repos_command(args, ctx, selected=[])

        self.assertEqual(cm.exception.code, 1)
        mock_run_command.assert_not_called()
        self.assertTrue(err.getvalue().strip())


class TestEmptySelection(unittest.TestCase):
    def _ctx(self) -> CLIContext:
        return CLIContext(
            config_merged={},
            repositories_base_dir="/base/dir",
            all_repositories=[],
            binaries_dir="/bin/dir",
            user_config_path="~/.config/pkgmgr/config.yaml",
        )

    def _args(self, command: str, identifiers: list[str]) -> SimpleNamespace:
        return SimpleNamespace(
            command=command,
            identifiers=identifiers,
            all=False,
            category=[],
            string="",
            tag=[],
            preview=False,
        )

    def test_an_identifier_that_matches_nothing_fails_and_changes_nothing(self) -> None:
        actions = {
            "install": "pkgmgr.cli.commands.repos.install_repos",
            "deinstall": "pkgmgr.cli.commands.repos.deinstall_repos",
            "delete": "pkgmgr.cli.commands.repos.delete_repos",
        }
        for command, action in actions.items():
            with self.subTest(command=command), patch(action) as run:
                stdout, stderr = io.StringIO(), io.StringIO()
                with (
                    redirect_stdout(stdout),
                    redirect_stderr(stderr),
                    self.assertRaises(SystemExit) as raised,
                ):
                    handle_repos_command(self._args(command, ["nope"]), self._ctx(), [])
                self.assertEqual(raised.exception.code, 1)
                self.assertEqual(stdout.getvalue(), "")
                self.assertNotEqual(stderr.getvalue(), "")
                run.assert_not_called()

    def test_outside_every_repository_install_warns_and_succeeds(self) -> None:
        with patch("pkgmgr.cli.commands.repos.install_repos") as run:
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                handle_repos_command(self._args("install", []), self._ctx(), [])
        self.assertEqual(stdout.getvalue(), "")
        self.assertNotEqual(stderr.getvalue(), "")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
