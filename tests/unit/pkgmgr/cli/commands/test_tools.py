from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pkgmgr.cli.context import CLIContext
from tests.support.cli import run_cli
from tests.support.git_sandbox import isolated_root

EDITOR_COMMANDS = (("code",), ("workspace", "open"))


class ToolCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.workspaces = os.path.join(self.root, "workspaces")
        self.paths = [os.path.join(self.root, name) for name in ("one", "two")]
        editor = patch("pkgmgr.cli.tools.vscode.shutil.which", return_value="/bin/code")
        self.which = editor.start()
        self.addCleanup(editor.stop)

    def _try(self, *argv: str) -> tuple[list, int, str, str]:
        """
        Args:
            argv: the command with its options and repositories.

        Returns:
            The programs it started, its exit code, and what it printed on
            standard output and standard error.
        """
        repos = [
            {
                "provider": "github.com",
                "account": "acme",
                "repository": os.path.basename(path),
                "directory": path,
            }
            for path in self.paths
        ]
        ctx = CLIContext(
            config_merged={"directories": {"workspaces": self.workspaces}},
            repositories_base_dir=self.root,
            all_repositories=repos,
            binaries_dir=os.path.join(self.root, "bin"),
            user_config_path=os.path.join(self.root, "config.yaml"),
        )
        with patch("pkgmgr.core.command.run._execute", return_value=(0, "", "")) as run:
            code, out, err = run_cli([*argv], ctx)
        return [started.args[0] for started in run.call_args_list], code, out, err

    def _run(self, *argv: str) -> tuple[list, str]:
        """
        Args:
            argv: the command and its options, for the repositories one and two.

        Returns:
            The programs it started, and what it printed.
        """
        started, code, out, err = self._try(*argv, "one", "two")
        self.assertEqual((code, err), (0, ""))
        return started, out

    def test_explore_and_terminal_open_the_directory_of_each_repository(self) -> None:
        for command, *program, directory in (
            ("explore", "setsid", "nautilus", "{}"),
            ("terminal", "gnome-terminal", "--tab", "--working-directory={}"),
        ):
            with self.subTest(command=command):
                self.assertEqual(
                    self._run(command)[0],
                    [[*program, directory.format(path)] for path in self.paths],
                )

    def test_the_editor_opens_one_workspace_with_all_repositories(self) -> None:
        workspace = os.path.join(self.workspaces, "one_two.code-workspace")
        for command in EDITOR_COMMANDS:
            with self.subTest(command=" ".join(command)):
                self.assertEqual(self._run(*command)[0], [["code", workspace]])

    def test_a_preview_starts_and_writes_nothing(self) -> None:
        for command in (("explore",), ("terminal",), *EDITOR_COMMANDS):
            with self.subTest(command=" ".join(command)):
                started, out = self._run(*command, "--preview")

                self.assertEqual(started, [])
                self.assertIn("one", out)
        self.assertFalse(os.path.exists(self.workspaces))

    def test_outside_every_repository_nothing_opens_and_the_command_fails(self) -> None:
        for command in (("explore",), ("terminal",), *EDITOR_COMMANDS):
            with self.subTest(command=" ".join(command)):
                started, code, out, err = self._try(*command)

                self.assertEqual((started, code, out), ([], 1, ""))
                self.assertIn(self.root, err)

    def test_without_the_editor_the_command_fails_and_says_so(self) -> None:
        self.which.return_value = None
        for command in EDITOR_COMMANDS:
            with self.subTest(command=" ".join(command)):
                started, code, out, err = self._try(*command, "one")

                self.assertEqual((started, code, out), ([], 1, ""))
                self.assertIn("not found in PATH", err)


if __name__ == "__main__":
    unittest.main()
