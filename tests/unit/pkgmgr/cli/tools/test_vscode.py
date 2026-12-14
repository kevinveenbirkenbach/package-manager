from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

Repository = dict[str, Any]


class TestOpenVSCodeWorkspace(unittest.TestCase):
    def test_no_selected_repos_prints_message_and_returns(self) -> None:
        from pkgmgr.cli.tools.vscode import open_vscode_workspace

        ctx = SimpleNamespace(config_merged={}, all_repositories=[])

        with patch("builtins.print") as p:
            open_vscode_workspace(ctx, [])

        p.assert_called_once()
        self.assertIn("No repositories selected.", str(p.call_args[0][0]))

    def test_raises_if_code_cli_missing(self) -> None:
        from pkgmgr.cli.tools.vscode import open_vscode_workspace

        ctx = SimpleNamespace(config_merged={}, all_repositories=[])
        selected: list[Repository] = [
            {"provider": "github.com", "account": "x", "repository": "y"}
        ]

        with (
            patch("pkgmgr.cli.tools.vscode.shutil.which", return_value=None),
            self.assertRaises(RuntimeError) as cm,
        ):
            open_vscode_workspace(ctx, selected)

        self.assertIn("VS Code CLI ('code') not found", str(cm.exception))

    def test_raises_if_identifier_contains_slash(self) -> None:
        from pkgmgr.cli.tools.vscode import open_vscode_workspace

        ctx = SimpleNamespace(
            config_merged={"directories": {"workspaces": "~/Workspaces"}},
            all_repositories=[],
        )
        selected: list[Repository] = [
            {"provider": "github.com", "account": "x", "repository": "y"}
        ]

        with (
            patch("pkgmgr.cli.tools.vscode.shutil.which", return_value="/usr/bin/code"),
            patch(
                "pkgmgr.cli.tools.vscode.get_repo_identifier",
                return_value="github.com/x/y",
            ),
            self.assertRaises(RuntimeError) as cm,
        ):
            open_vscode_workspace(ctx, selected)

        msg = str(cm.exception)
        self.assertIn("not yet identified", msg)
        self.assertIn("identifier contains '/'", msg)

    def test_creates_workspace_file_and_calls_code(self) -> None:
        from pkgmgr.cli.tools.vscode import open_vscode_workspace

        with tempfile.TemporaryDirectory() as tmp:
            workspaces_dir = os.path.join(tmp, "Workspaces")
            repo_path = os.path.join(tmp, "Repos", "dotlinker")

            ctx = SimpleNamespace(
                config_merged={"directories": {"workspaces": workspaces_dir}},
                all_repositories=[],
                repositories_base_dir=os.path.join(tmp, "Repos"),
            )
            selected: list[Repository] = [
                {
                    "provider": "github.com",
                    "account": "kevin",
                    "repository": "dotlinker",
                }
            ]

            with (
                patch(
                    "pkgmgr.cli.tools.vscode.shutil.which", return_value="/usr/bin/code"
                ),
                patch(
                    "pkgmgr.cli.tools.vscode.get_repo_identifier",
                    return_value="dotlinker",
                ),
                patch(
                    "pkgmgr.cli.tools.vscode.resolve_repository_path",
                    return_value=repo_path,
                ),
                patch("pkgmgr.cli.tools.vscode.run_command") as run_cmd,
            ):
                open_vscode_workspace(ctx, selected)

            workspace_file = os.path.join(workspaces_dir, "dotlinker.code-workspace")
            self.assertTrue(os.path.exists(workspace_file))

            with open(workspace_file, encoding="utf-8") as f:
                data = json.load(f)

            self.assertEqual(data["folders"], [{"path": repo_path}])
            self.assertEqual(data["settings"], {})

            run_cmd.assert_called_once_with(["code", workspace_file])

    def _open_dotlinker(
        self, workspaces_dir: str, run_cmd: MagicMock, *extra: Any
    ) -> None:
        """
        Args:
            workspaces_dir: the configured workspaces directory.
            run_cmd: the mock that replaces run_command.
            extra: further patches active during the call.
        """
        from pkgmgr.cli.tools.vscode import open_vscode_workspace

        ctx = SimpleNamespace(
            config_merged={"directories": {"workspaces": workspaces_dir}},
            all_repositories=[],
        )
        selected: list[Repository] = [
            {"provider": "github.com", "account": "kevin", "repository": "dotlinker"}
        ]
        with ExitStack() as stack:
            stack.enter_context(
                patch(
                    "pkgmgr.cli.tools.vscode.shutil.which", return_value="/usr/bin/code"
                )
            )
            stack.enter_context(
                patch(
                    "pkgmgr.cli.tools.vscode.get_repo_identifier",
                    return_value="dotlinker",
                )
            )
            stack.enter_context(
                patch(
                    "pkgmgr.cli.tools.vscode.resolve_repository_path",
                    return_value="/new/path",
                )
            )
            stack.enter_context(patch("pkgmgr.cli.tools.vscode.run_command", run_cmd))
            for extra_patch in extra:
                stack.enter_context(extra_patch)
            open_vscode_workspace(ctx, selected)

    def test_uses_existing_workspace_file_without_overwriting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspaces_dir = os.path.join(tmp, "Workspaces")
            os.makedirs(workspaces_dir, exist_ok=True)

            workspace_file = os.path.join(workspaces_dir, "dotlinker.code-workspace")
            original = {"folders": [{"path": "/original"}], "settings": {"x": 1}}
            with open(workspace_file, "w", encoding="utf-8") as f:
                json.dump(original, f)

            run_cmd = MagicMock()
            self._open_dotlinker(workspaces_dir, run_cmd)

            with open(workspace_file, encoding="utf-8") as f:
                data = json.load(f)

            self.assertEqual(data, original)
            run_cmd.assert_called_once_with(["code", workspace_file])

    def test_a_failed_write_or_close_raises_and_removes_the_new_workspace_file(
        self,
    ) -> None:
        real_open = open

        class FailingClose:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                self.handle = real_open(*args, **kwargs)

            def __getattr__(self, name: str) -> Any:
                return getattr(self.handle, name)

            def __enter__(self) -> Any:
                return self

            def __exit__(self, *exc: object) -> None:
                self.handle.close()
                raise OSError("No space left on device")

        failures = {
            "write": lambda: patch(
                "pkgmgr.cli.tools.vscode.json.dump",
                side_effect=OSError("No space left on device"),
            ),
            "write raising FileExistsError": lambda: patch(
                "pkgmgr.cli.tools.vscode.json.dump",
                side_effect=FileExistsError(17, "File exists"),
            ),
            "close": lambda: patch(
                "pkgmgr.cli.tools.vscode.open", FailingClose, create=True
            ),
        }
        for stage, failure in failures.items():
            with self.subTest(stage), tempfile.TemporaryDirectory() as tmp:
                workspaces_dir = os.path.join(tmp, "Workspaces")
                run_cmd = MagicMock()

                with self.assertRaises(OSError):
                    self._open_dotlinker(workspaces_dir, run_cmd, failure())

                self.assertFalse(
                    os.path.lexists(
                        os.path.join(workspaces_dir, "dotlinker.code-workspace")
                    )
                )
                run_cmd.assert_not_called()

    def test_a_shell_metacharacter_identifier_reaches_code_as_one_argument(
        self,
    ) -> None:
        from pkgmgr.cli.tools.vscode import open_vscode_workspace

        identifier = 'x"$(echo pwned);y`id`'
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = os.path.join(tmp, "bin")
            os.makedirs(bin_dir)
            code_cli = os.path.join(bin_dir, "code")
            with open(code_cli, "w", encoding="utf-8") as f:
                f.write(
                    '#!/bin/sh\nprintf %s "$*" > "$0.argv"\nprintf %s "$#" >> "$0.argv"\n'
                )
            os.chmod(code_cli, 0o700)
            workspaces_dir = os.path.join(tmp, "Workspaces")
            ctx = SimpleNamespace(
                config_merged={"directories": {"workspaces": workspaces_dir}},
                all_repositories=[],
            )
            with (
                patch.dict(
                    os.environ, {"PATH": bin_dir + os.pathsep + os.environ["PATH"]}
                ),
                patch(
                    "pkgmgr.cli.tools.vscode.get_repo_identifier",
                    return_value=identifier,
                ),
                patch(
                    "pkgmgr.cli.tools.vscode.resolve_repository_path",
                    return_value=tmp,
                ),
                redirect_stdout(io.StringIO()),
            ):
                open_vscode_workspace(ctx, [{"repository": identifier}])

            workspace_file = os.path.join(
                workspaces_dir, f"{identifier}.code-workspace"
            )
            with open(code_cli + ".argv", encoding="utf-8") as f:
                self.assertEqual(f.read(), workspace_file + "1")
            self.assertTrue(os.path.isfile(workspace_file))
