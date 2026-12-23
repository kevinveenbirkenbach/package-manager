"""
Unit tests for pkgmgr.cli.commands.repos

We focus on the behaviour of handle_repos_command(...) for the "path" and
"shell" commands.

Goals:

  * "path" should:
      - print repo["directory"] if present, with "~" expanded
      - print the path below the repositories base directory otherwise
      - handle "no selected repos" gracefully

  * "shell" should:
      - call run_command(...) with cwd set to the same directory
"""

from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stdout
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

    def _printed_path(self, **settings: str) -> str:
        repo = {
            "provider": "github.com",
            "account": "kevinveenbirkenbach",
            "repository": "package-manager",
            **settings,
        }
        args = SimpleNamespace(
            command="path",
            preview=False,
            list=False,
            system=False,
            extra_args=[],
        )

        buf = io.StringIO()
        with redirect_stdout(buf):
            handle_repos_command(args, self._make_ctx([repo]), selected=[repo])
        return buf.getvalue().rstrip("\n")

    def test_path_uses_explicit_directory_if_present(self) -> None:
        self.assertEqual(
            self._printed_path(directory="/custom/path/pkgmgr"), "/custom/path/pkgmgr"
        )

    def test_path_expands_the_home_directory(self) -> None:
        with patch.dict(os.environ, {"HOME": "/home/me"}):
            self.assertEqual(
                self._printed_path(directory="~/work/pkgmgr"), "/home/me/work/pkgmgr"
            )

    def test_path_lies_below_the_base_directory_if_directory_is_missing(self) -> None:
        self.assertEqual(
            self._printed_path(),
            "/base/dir/github.com/kevinveenbirkenbach/package-manager",
        )

    def test_path_with_no_selected_repos_prints_message(self) -> None:
        """
        When 'selected' is empty, the 'path' command should print a friendly
        message and not raise.
        """
        ctx = self._make_ctx(repositories=[])
        args = SimpleNamespace(
            command="path",
            preview=False,
            list=False,
            system=False,
            extra_args=[],
        )

        buf = io.StringIO()
        with redirect_stdout(buf):
            handle_repos_command(args, ctx, selected=[])

        output = buf.getvalue()
        self.assertIn("No repositories selected for path", output)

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

        with patch("pkgmgr.cli.commands.repos.run_command") as mock_run_command:
            buf = io.StringIO()
            with redirect_stdout(buf):
                handle_repos_command(args, ctx, selected=repos)

        # run_command should be invoked with cwd set to the resolved path
        mock_run_command.assert_called_once()
        called_args, called_kwargs = mock_run_command.call_args

        self.assertEqual(["/bin/sh", "-c", "echo hello"], called_args[0])
        self.assertEqual(
            "/base/dir/github.com/kevinveenbirkenbach/package-manager",
            called_kwargs["cwd"],
        )
        self.assertFalse(called_kwargs["preview"])

    def test_shell_without_command_exits_with_error(self) -> None:
        """
        'shell' without -c/--command should print an error and exit with code 2.
        """
        repos: list[Repository] = []
        ctx = self._make_ctx(repos)

        args = SimpleNamespace(
            command="shell",
            preview=False,
            shell_command=[],
        )

        buf = io.StringIO()
        with redirect_stdout(buf), self.assertRaises(SystemExit) as cm:
            handle_repos_command(args, ctx, selected=repos)

        self.assertEqual(cm.exception.code, 2)
        output = buf.getvalue()
        self.assertIn("'shell' requires a command via -c/--command", output)


if __name__ == "__main__":
    unittest.main()
