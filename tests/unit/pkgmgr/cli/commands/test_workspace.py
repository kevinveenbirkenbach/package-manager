from __future__ import annotations

import errno
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser


class WorkspaceFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        self.make_directories()
        self.write_workspace()
        self.write_history_copy()
        self.write_settings()
        self.ctx = self.make_context()

    def make_directories(self) -> None:
        self.cloud = self.home / "Clouds" / "Workspaces"
        self.cloud.mkdir(parents=True)
        (self.home / "Workspaces").symlink_to(self.cloud)
        self.repos = self.home / "Repositories"
        self.old = self.repos / "old"
        self.new = self.repos / "new"
        self.old.mkdir(parents=True)
        self.new.mkdir()

    def write_workspace(self) -> None:
        self.workspace = self.home / "Workspaces" / "main.code-workspace"
        self.workspace.write_text(
            json.dumps(
                {
                    "folders": [{"path": "../Repositories/old"}],
                    "settings": {"git.ignoreLimitWarning": True},
                }
            ),
            encoding="utf-8",
        )

    def write_history_copy(self) -> None:
        history = self.cloud / "History" / "x"
        history.mkdir(parents=True)
        (history / "copy.code-workspace").write_text(
            json.dumps({"folders": [{"path": str(self.old)}]}), encoding="utf-8"
        )

    def write_settings(self) -> None:
        self.settings = self.home / "settings.json"
        self.settings.write_text(
            json.dumps(
                {
                    "permissions": {
                        "allow": ["Read"],
                        "additionalDirectories": [str(self.old)],
                    }
                }
            ),
            encoding="utf-8",
        )

    def make_context(self) -> CLIContext:
        return CLIContext(
            config_merged={
                "directories": {"workspaces": str(self.home / "Workspaces")}
            },
            repositories_base_dir=str(self.repos),
            all_repositories=[
                {
                    "provider": "github.com",
                    "account": "acme",
                    "repository": "new",
                    "directory": str(self.new),
                }
            ],
            binaries_dir=str(self.home / "bin"),
            user_config_path=str(self.home / "config.yaml"),
        )

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        args = create_parser("pkgmgr").parse_args(list(argv))
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(err):
            try:
                dispatch_command(args, self.ctx)
            except SystemExit as exit_:
                code = exit_.code
        return code, out.getvalue(), err.getvalue()

    def add(self, *extra: str) -> tuple[int, str, str]:
        return self.run_cli(
            "workspace",
            "add",
            str(self.new),
            "--workspace",
            str(self.workspace),
            "--agent",
            "claude",
            "--settings",
            str(self.settings),
            *extra,
        )

    def snapshot(self) -> tuple[bytes, bytes]:
        return self.workspace.read_bytes(), self.settings.read_bytes()


class TestWorkspaceCommand(WorkspaceFixture):
    def assert_locates_only_the_workspace(self) -> None:
        code, out, _ = self.run_cli("workspace", "locate", "--folder", str(self.old))
        self.assertEqual((code, out.split()), (0, [str(self.workspace)]))

    def test_locate_reads_relative_folders_through_the_linked_workspaces_dir_and_skips_history(
        self,
    ) -> None:
        self.assert_locates_only_the_workspace()

    def test_locate_skips_a_workspace_whose_type_check_is_denied(self) -> None:
        denied = self.cloud / "denied.code-workspace"
        denied.write_text(
            json.dumps({"folders": [{"path": str(self.old)}]}), encoding="utf-8"
        )
        is_file = Path.is_file

        def probe(path: Path) -> bool:
            if path.name == denied.name:
                raise PermissionError(13, "Permission denied")
            return is_file(path)

        with patch.object(Path, "is_file", probe):
            self.assert_locates_only_the_workspace()

    def test_negative_control_a_folder_outside_the_workspace_is_not_located(
        self,
    ) -> None:
        code, out, _ = self.run_cli(
            "workspace", "locate", "--folder", str(self.new), "--root", str(self.cloud)
        )
        self.assertEqual((code, out), (0, ""))

    def test_add_with_agent_appends_a_relative_folder_and_an_additional_directory(
        self,
    ) -> None:
        code, out, err = self.add()
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out.splitlines(),
            [
                f"workspace: added {self.workspace}",
                f"settings: added {self.settings}",
            ],
        )
        workspace = json.loads(self.workspace.read_text(encoding="utf-8"))
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(
            workspace["folders"],
            [{"path": "../Repositories/old"}, {"path": "../Repositories/new"}],
        )
        self.assertEqual(workspace["settings"], {"git.ignoreLimitWarning": True})
        self.assertEqual(
            settings["permissions"],
            {
                "allow": ["Read"],
                "additionalDirectories": [str(self.old), str(self.new)],
            },
        )
        self.assertEqual(
            [data.decode("utf-8")[-1] for data in self.snapshot()],
            ["}", "}"],
        )

    def test_add_keeps_a_trailing_newline_the_indent_and_the_file_mode(self) -> None:
        self.settings.write_text(
            self.settings.read_text(encoding="utf-8") + "\n", encoding="utf-8"
        )
        self.settings.chmod(0o600)
        self.add()
        settings_text = self.settings.read_text(encoding="utf-8")
        workspace_text = self.workspace.read_text(encoding="utf-8")
        self.assertTrue(settings_text.endswith("}\n"))
        self.assertIn('\n  "permissions"', settings_text)
        self.assertIn('\n    "folders"', workspace_text)
        self.assertEqual(self.settings.stat().st_mode & 0o777, 0o600)

    def test_add_keeps_the_extended_attributes_of_the_settings_file(self) -> None:
        try:
            os.setxattr(self.settings, "user.pkgmgr-test", b"kept")
        except OSError as error:
            if error.errno not in (errno.ENOTSUP, errno.EOPNOTSUPP):
                raise
            self.skipTest(f"no extended attributes on {self.settings.parent}")
        code, _, err = self.add()
        self.assertEqual(code, 0, err)
        self.assertEqual(os.getxattr(self.settings, "user.pkgmgr-test"), b"kept")

    def test_add_drops_extended_attributes_the_settings_file_lacks(self) -> None:
        mkstemp = tempfile.mkstemp

        def inheriting_mkstemp(*args, **kwargs):
            handle, path = mkstemp(*args, **kwargs)
            os.setxattr(path, "user.pkgmgr-inherited", b"leak")
            return handle, path

        try:
            os.setxattr(self.settings, "user.pkgmgr-probe", b"")
            os.removexattr(self.settings, "user.pkgmgr-probe")
        except OSError as error:
            if error.errno not in (errno.ENOTSUP, errno.EOPNOTSUPP):
                raise
            self.skipTest(f"no extended attributes on {self.settings.parent}")
        with patch(
            "pkgmgr.cli.tools.workspace.tempfile.mkstemp",
            side_effect=inheriting_mkstemp,
        ):
            code, _, err = self.add()
        self.assertEqual(code, 0, err)
        self.assertNotIn("user.pkgmgr-inherited", os.listxattr(self.settings))

    def test_add_without_agent_leaves_the_settings_file_alone(self) -> None:
        settings = self.settings.read_bytes()
        code, out, _ = self.run_cli(
            "workspace", "add", str(self.new), "--workspace", str(self.workspace)
        )
        self.assertEqual(
            (code, out.splitlines()), (0, [f"workspace: added {self.workspace}"])
        )
        self.assertEqual(self.settings.read_bytes(), settings)

    def test_a_second_add_changes_nothing(self) -> None:
        self.add()
        before = self.snapshot()
        _, out, _ = self.add()
        self.assertEqual(
            out.splitlines(),
            [
                f"workspace: present {self.workspace}",
                f"settings: present {self.settings}",
            ],
        )
        self.assertEqual(self.snapshot(), before)

    def test_a_dry_run_writes_nothing(self) -> None:
        before = self.snapshot()
        _, out, _ = self.add("--dry-run")
        self.assertIn("(dry run)", out)
        self.assertEqual(self.snapshot(), before)

    def test_a_relative_or_missing_directory_is_refused_before_any_write(
        self,
    ) -> None:
        before = self.snapshot()
        for target in ("Repositories/new", str(self.repos / "absent")):
            with self.subTest(target=target):
                code, _, err = self.run_cli(
                    "workspace",
                    "add",
                    target,
                    "--workspace",
                    str(self.workspace),
                    "--agent",
                    "claude",
                    "--settings",
                    str(self.settings),
                )
                self.assertEqual(code, 2)
                self.assertIn("is no existing absolute directory", err)
        self.assertEqual(self.snapshot(), before)

    def test_comments_and_trailing_commas_are_read_as_the_editor_does(self) -> None:
        self.workspace.write_text(
            '{\n  // repositories\n  "folders": [{"path": "../Repositories/old"},],\n'
            '  /* "folders": [] */ "settings": {"url": "http://x/*y*/"},\n}\n',
            encoding="utf-8",
        )
        located = self.run_cli("workspace", "locate", "--folder", str(self.old))
        checked = self.run_cli(
            "workspace", "check", str(self.old), "--workspace", str(self.workspace)
        )
        self.assertEqual(located[:2], (0, f"{self.workspace}\n"))
        self.assertEqual(checked[:2], (0, "workspace: yes\nwritable: yes\n"))

    def test_add_refuses_a_file_with_comments_before_any_write(self) -> None:
        self.settings.write_text(
            "// keep me\n" + self.settings.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        before = self.snapshot()
        code, _, err = self.add()
        self.assertEqual(code, 2)
        self.assertIn("has comments", err)
        self.assertEqual(self.snapshot(), before)

    def test_add_rewrites_a_file_with_trailing_commas_without_comments(self) -> None:
        self.workspace.write_text(
            '{"folders": [{"path": "../Repositories/old"},],}', encoding="utf-8"
        )
        code, _, err = self.add()
        self.assertEqual(code, 0, err)
        self.assertEqual(
            json.loads(self.workspace.read_text(encoding="utf-8"))["folders"],
            [{"path": "../Repositories/old"}, {"path": "../Repositories/new"}],
        )

    def test_a_file_that_is_no_utf8_is_skipped_by_locate_and_refused_by_add(
        self,
    ) -> None:
        (self.cloud / "broken.code-workspace").write_bytes(b'{"folders": "\xff"}')
        located = self.run_cli("workspace", "locate", "--folder", str(self.old))
        self.workspace.write_bytes(b'{"folders": "\xff"}')
        code, _, err = self.add()
        self.assertEqual(located[:2], (0, f"{self.workspace}\n"))
        self.assertEqual(code, 2)
        self.assertIn(f"cannot read {self.workspace}", err)

    def test_a_wrongly_typed_value_is_a_usage_error_before_any_write(self) -> None:
        cases = {
            "permissions is no JSON object": [
                {"permissions": None},
                {"permissions": ["Read"]},
            ],
            "permissions.additionalDirectories is no JSON array": [
                {"permissions": {"additionalDirectories": None}},
                {"permissions": {"additionalDirectories": "/x"}},
            ],
            "holds a non-string entry": [
                {"permissions": {"additionalDirectories": [1]}},
                {"permissions": {"additionalDirectories": [None]}},
            ],
        }
        for message, contents in cases.items():
            for content in contents:
                with self.subTest(content=content):
                    self.settings.write_text(json.dumps(content), encoding="utf-8")
                    before = self.snapshot()
                    code, _, err = self.add()
                    self.assertEqual((code, self.snapshot()), (2, before))
                    self.assertIn(message, err)
        for folders in (None, {"path": "../Repositories/new"}):
            with self.subTest(folders=folders):
                self.workspace.write_text(
                    json.dumps({"folders": folders}), encoding="utf-8"
                )
                before = self.snapshot()
                code, _, err = self.add()
                self.assertEqual((code, self.snapshot()), (2, before))
                self.assertIn("folders is no JSON array", err)

    def test_settings_without_agent_is_a_usage_error(self) -> None:
        before = self.snapshot()
        code, _, err = self.run_cli(
            "workspace",
            "add",
            str(self.new),
            "--workspace",
            str(self.workspace),
            "--settings",
            str(self.settings),
        )
        self.assertEqual(code, 2)
        self.assertIn("--settings only with --agent", err)
        self.assertEqual(self.snapshot(), before)

    def test_add_resolves_a_repository_identifier_to_its_directory(self) -> None:
        code, _, err = self.run_cli(
            "workspace",
            "add",
            "new",
            "--workspace",
            str(self.workspace),
            "--agent",
            "claude",
            "--settings",
            str(self.settings),
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(
            json.loads(self.workspace.read_text(encoding="utf-8"))["folders"][-1],
            {"path": "../Repositories/new"},
        )
        self.assertIn(
            str(self.new),
            json.loads(self.settings.read_text(encoding="utf-8"))["permissions"][
                "additionalDirectories"
            ],
        )

    def test_check_reports_a_listed_writable_directory(self) -> None:
        self.add()
        check = (
            "workspace",
            "check",
            str(self.new),
            "--workspace",
            str(self.workspace),
        )
        code, out, _ = self.run_cli(
            *check, "--agent", "claude", "--settings", str(self.settings)
        )
        self.assertEqual(
            (code, out.splitlines()),
            (0, ["workspace: yes", "settings: yes", "writable: yes"]),
        )
        code, out, _ = self.run_cli(*check)
        self.assertEqual(
            (code, out.splitlines()), (0, ["workspace: yes", "writable: yes"])
        )
        self.assertEqual(list(self.new.iterdir()), [])

    @unittest.skipIf(os.geteuid() == 0, "root writes into a read-only directory")
    def test_check_asks_for_a_restart_only_when_the_settings_list_it_but_it_is_not_writable(
        self,
    ) -> None:
        self.new.chmod(0o555)
        self.addCleanup(self.new.chmod, 0o755)
        check = (
            "workspace",
            "check",
            str(self.new),
            "--workspace",
            str(self.workspace),
            "--agent",
            "claude",
            "--settings",
            str(self.settings),
        )
        unlisted = self.run_cli(*check)
        workspace = json.loads(self.workspace.read_text(encoding="utf-8"))
        workspace["folders"].append({"path": "../Repositories/new"})
        self.workspace.write_text(json.dumps(workspace), encoding="utf-8")
        workspace_only = self.run_cli(*check)
        self.add()
        listed = self.run_cli(*check)
        self.assertEqual(
            (unlisted[0], unlisted[1].splitlines()[-1]),
            (1, "restart: not enough, add it first"),
        )
        self.assertEqual(
            (workspace_only[1].splitlines()[0], workspace_only[1].splitlines()[-1]),
            ("workspace: yes", "restart: not enough, add it first"),
        )
        self.assertEqual(
            (listed[0], listed[1].splitlines()[-1]), (1, "restart: needed")
        )

    def code_with_existing_workspace(self, folder: Path) -> str:
        workspace_file = self.home / "Workspaces" / "new.code-workspace"
        workspace_file.write_text(
            json.dumps({"folders": [{"path": str(folder)}]}), encoding="utf-8"
        )
        before = workspace_file.read_bytes()
        with (
            patch("pkgmgr.cli.tools.vscode.shutil.which", return_value="/usr/bin/code"),
            patch("pkgmgr.cli.tools.vscode.run_command"),
        ):
            code, _, err = self.run_cli("code", "new")
        self.assertEqual(code, 0, err)
        self.assertEqual(workspace_file.read_bytes(), before)
        return err

    def test_code_warns_on_a_stale_folder_and_keeps_the_file(self) -> None:
        err = self.code_with_existing_workspace(self.old)
        self.assertEqual(len(err.splitlines()), 1)
        self.assertIn("new.code-workspace", err)
        self.assertIn(str(self.new), err)

    def test_code_stays_silent_when_the_existing_workspace_matches(self) -> None:
        self.assertEqual(self.code_with_existing_workspace(self.new), "")

    def test_code_is_an_alias_of_workspace_open(self) -> None:
        calls = []
        for argv in (("code", "new"), ("workspace", "open", "new")):
            with (
                patch(
                    "pkgmgr.cli.tools.vscode.shutil.which", return_value="/usr/bin/code"
                ),
                patch("pkgmgr.cli.tools.vscode.run_command") as run_command,
            ):
                code, _, err = self.run_cli(*argv)
            self.assertEqual(code, 0, err)
            calls.append(run_command.call_args_list)
        workspace_file = self.home / "Workspaces" / "new.code-workspace"
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(len(calls[0]), 1)
        self.assertEqual(calls[0][0].args, (["code", str(workspace_file)],))
        self.assertEqual(
            json.loads(workspace_file.read_text(encoding="utf-8"))["folders"],
            [{"path": str(self.new)}],
        )
