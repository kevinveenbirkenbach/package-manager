from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from typing import Any
from unittest.mock import call, patch

from pkgmgr.cli.commands.tools import handle_tools_command

Repository = dict[str, Any]


class _Args:
    """
    Simple helper object to mimic argparse.Namespace for handle_tools_command.
    """

    def __init__(self, command: str) -> None:
        self.command = command


class TestHandleToolsCommand(unittest.TestCase):
    """
    Unit tests for pkgmgr.cli.commands.tools.handle_tools_command.

    We focus on:
      - Correct path resolution and shell commands for 'explore' and 'terminal'.
      - For 'code': delegation to pkgmgr.cli.tools.open_vscode_workspace.
    """

    def setUp(self) -> None:
        self.repos: list[Repository] = [
            {"alias": "repo1", "directory": "/tmp/repo1"},
            {"alias": "repo2", "directory": "/tmp/repo2"},
        ]

        self.ctx = SimpleNamespace(
            config_merged={"directories": {"workspaces": "~/Workspaces"}},
            all_repositories=self.repos,
            repositories_base_dir="/base/dir",
        )

    def _patch_run_command(self):
        return patch("pkgmgr.cli.commands.tools.run_command")

    # ------------------------------------------------------------------ #
    # Tests for 'explore'
    # ------------------------------------------------------------------ #

    def test_explore_uses_directory_paths(self) -> None:
        args = _Args(command="explore")

        with self._patch_run_command() as mock_run_command:
            handle_tools_command(args, self.ctx, self.repos)

        expected_calls = [
            call('nautilus "/tmp/repo1" & disown'),
            call('nautilus "/tmp/repo2" & disown'),
        ]
        self.assertEqual(mock_run_command.call_args_list, expected_calls)

    # ------------------------------------------------------------------ #
    # Tests for 'terminal'
    # ------------------------------------------------------------------ #

    def test_terminal_uses_directory_paths(self) -> None:
        args = _Args(command="terminal")

        with self._patch_run_command() as mock_run_command:
            handle_tools_command(args, self.ctx, self.repos)

        expected_calls = [
            call('gnome-terminal --tab --working-directory="/tmp/repo1"'),
            call('gnome-terminal --tab --working-directory="/tmp/repo2"'),
        ]
        self.assertEqual(mock_run_command.call_args_list, expected_calls)

    # ------------------------------------------------------------------ #
    # Tests for 'code'
    # ------------------------------------------------------------------ #

    def test_code_delegates_to_open_vscode_workspace(self) -> None:
        args = _Args(command="code")

        with patch("pkgmgr.cli.commands.tools.open_vscode_workspace") as m:
            handle_tools_command(args, self.ctx, self.repos)

        m.assert_called_once_with(self.ctx, self.repos)

    def test_code_without_vscode_fails_without_a_traceback(self) -> None:
        args = _Args(command="code")
        err = io.StringIO()

        with (
            patch(
                "pkgmgr.cli.commands.tools.open_vscode_workspace",
                side_effect=RuntimeError("VS Code CLI ('code') not found in PATH."),
            ),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            handle_tools_command(args, self.ctx, self.repos)

        self.assertEqual(raised.exception.code, 1)
        self.assertTrue(err.getvalue().strip())

    def test_an_empty_selection_opens_nothing_and_fails(self) -> None:
        for command in ("explore", "terminal", "code"):
            with self.subTest(command=command):
                args = _Args(command=command)
                err = io.StringIO()

                with (
                    self._patch_run_command() as mock_run_command,
                    patch("pkgmgr.cli.commands.tools.open_vscode_workspace") as opened,
                    redirect_stderr(err),
                    self.assertRaises(SystemExit) as raised,
                ):
                    handle_tools_command(args, self.ctx, [])

                self.assertEqual(raised.exception.code, 1)
                mock_run_command.assert_not_called()
                opened.assert_not_called()
                self.assertTrue(err.getvalue().strip())
