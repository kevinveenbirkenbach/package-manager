from __future__ import annotations

import io
import os
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml

from pkgmgr import cli
from pkgmgr.cli.commands import config as config_cmd
from pkgmgr.cli.parser import create_parser
from tests.support.git_sandbox import (
    git,
    isolated_root,
    origin_and_repo,
    plant_hook,
)


class ConfigEditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg_dir = os.path.join(tmp.name, "pkgmgr")
        self.path = os.path.join(self.cfg_dir, "config.yaml")

    def _edit(self, returncode: int):
        with (
            patch(
                "subprocess.Popen",
                side_effect=AssertionError("the editor's output must not be captured"),
            ),
            patch("subprocess.call", return_value=returncode) as call,
        ):
            config_cmd.handle_config(
                types.SimpleNamespace(subcommand="edit"),
                types.SimpleNamespace(user_config_path=self.path),
            )
        return call

    def test_nano_inherits_the_terminal(self):
        call = self._edit(0)

        call.assert_called_once_with(["nano", self.path])

    def test_a_failing_editor_exits_with_its_code(self):
        with self.assertRaises(SystemExit) as raised:
            self._edit(3)

        self.assertEqual(raised.exception.code, 3)

    def test_edit_creates_the_missing_config_directory(self):
        self._edit(0)

        self.assertTrue(os.path.isdir(self.cfg_dir))

    def test_a_missing_editor_fails_on_stderr_without_a_traceback(self):
        err = io.StringIO()
        with (
            patch("subprocess.call", side_effect=FileNotFoundError("nano")),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            config_cmd.handle_config(
                types.SimpleNamespace(subcommand="edit"),
                types.SimpleNamespace(user_config_path=self.path),
            )

        self.assertEqual(raised.exception.code, 1)
        self.assertTrue(err.getvalue().strip())

    def test_edit_accepts_a_bare_filename(self):
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.makedirs(self.cfg_dir)
        os.chdir(self.cfg_dir)
        self.path = "config.yaml"

        call = self._edit(0)

        call.assert_called_once_with(["nano", "config.yaml"])


class ConfigDeleteTests(unittest.TestCase):
    def test_delete_refuses_a_dangling_config_dir_link(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        link = os.path.join(tmp.name, "pkgmgr")
        os.symlink(os.path.join(tmp.name, "unmounted"), link)
        args = create_parser("pkgmgr").parse_args(["config", "delete", "x"])
        ctx = types.SimpleNamespace(user_config_path=os.path.join(link, "config.yaml"))

        with (
            patch.object(config_cmd, "save_user_config") as save,
            self.assertRaises(FileNotFoundError),
        ):
            config_cmd.handle_config(args, ctx)

        save.assert_not_called()


USER_CONFIG = """\
# my own notes
repositories:
  # the one I use every day
  - provider: github.com
    account: acme
    repository: tool
    ignore: true
"""


class ConfigCommandTests(unittest.TestCase):
    def setUp(self):
        self.root = isolated_root(self, {})
        self.path = Path(self.root, "config.yaml")
        self.path.write_text(USER_CONFIG, encoding="utf-8")

    def _run(self, *argv: str) -> tuple[int, str]:
        args = create_parser("pkgmgr").parse_args(["config", *argv])
        shipped = {"provider": "github.com", "account": "acme", "repository": "shipped"}
        ctx = types.SimpleNamespace(
            user_config_path=str(self.path),
            config_merged={"directories": {"repositories": f"{self.root}/base"}},
            all_repositories=[shipped],
            binaries_dir=f"{self.root}/bin",
        )
        out, self.err = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(self.err):
            try:
                config_cmd.handle_config(args, ctx)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue()

    def _saved(self) -> dict:
        return yaml.safe_load(self.path.read_text(encoding="utf-8"))

    def test_a_command_that_changes_nothing_keeps_the_comments(self):
        for argv, expected in (
            (("delete", "typo"), 2),
            (("ignore", "typo", "--set", "true"), 2),
            (("ignore", "tool", "--set", "true"), 0),
        ):
            with self.subTest(argv=argv):
                self.assertEqual(self._run(*argv)[0], expected)
                self.assertEqual(self.path.read_text(encoding="utf-8"), USER_CONFIG)

    def test_an_entry_of_the_default_files_is_shown_but_never_changed(self):
        self.assertIn("github.com/acme/shipped", self._run("show", "shipped")[1])

        for argv in (("delete", "shipped"), ("ignore", "shipped", "--set", "true")):
            with self.subTest(argv=argv):
                self.assertEqual(self._run(*argv), (2, ""))
                self.assertIn(str(self.path), self.err.getvalue())
                self.assertEqual(self.path.read_text("utf-8"), USER_CONFIG)

    def test_show_of_an_unknown_name_prints_nothing_and_fails(self):
        self.assertEqual(self._run("show", "typo"), (2, ""))
        self.assertIn("typo", self.err.getvalue())

    def test_a_user_config_that_is_no_mapping_is_refused_and_named(self):
        self.path.write_text("- one\n", encoding="utf-8")

        for argv in (("delete", "tool"), ("init",)):
            with (
                self.subTest(argv=argv),
                self.assertRaisesRegex(RuntimeError, str(self.path)),
            ):
                self._run(*argv)
        self.assertEqual(self.path.read_text("utf-8"), "- one\n")

    def test_preview_and_list_name_the_entry_and_write_nothing(self):
        before = sorted(os.listdir(self.root))
        for command in (("delete", "tool"), ("ignore", "tool", "--set", "false")):
            for option in ("--preview", "--list"):
                with self.subTest(command=command, option=option):
                    code, out = self._run(*command, option)

                    self.assertEqual(code, 0)
                    self.assertIn("tool", out)
                    self.assertEqual(self.path.read_text("utf-8"), USER_CONFIG)
        self.assertEqual(sorted(os.listdir(self.root)), before)

    def test_without_names_nothing_is_changed_and_the_command_fails(self):
        for command in (("delete",), ("ignore", "--set", "false")):
            for option in ((), ("--all",)):
                with self.subTest(command=command, option=option):
                    self.assertEqual(self._run(*command, *option)[0], 2)
                    self.assertEqual(self.path.read_text("utf-8"), USER_CONFIG)

    def test_ignore_saves_a_changed_flag(self):
        self.assertEqual(self._run("ignore", "tool", "--set", "false")[0], 0)

        self.assertIs(self._saved()["repositories"][0]["ignore"], False)

    def test_delete_drops_the_entry(self):
        self.assertEqual(self._run("delete", "tool")[0], 0)

        self.assertEqual(self._saved()["repositories"], [])

    def test_ignore_reports_an_unknown_repository_without_a_repository_list(self):
        for content in ("directories:\n", "repositories:\n", ""):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")

                self.assertEqual(self._run("ignore", "tool", "--set", "true")[0], 2)
                self.assertEqual(self.path.read_text(encoding="utf-8"), content)

    def test_init_adds_a_folder_that_is_no_git_repository(self):
        owner = Path(self.root, "base", "github.com", "acme")
        (owner / "plain").mkdir(parents=True)
        origin_and_repo(str(owner))

        self.assertEqual(self._run("init")[0], 0)

        added = {entry["repository"]: entry for entry in self._saved()["repositories"]}
        self.assertLessEqual({"plain", "repo"}, set(added))
        self.assertTrue(added["plain"]["ignore"] and added["repo"]["ignore"])

    def test_init_adds_no_second_entry_for_another_spelling(self):
        named = self._saved()["repositories"][0]
        place = [named[key].upper() for key in ("provider", "account", "repository")]
        Path(self.root, "base", *place).mkdir(parents=True)

        self.assertEqual(self._run("init")[0], 0)

        self.assertEqual(self.path.read_text("utf-8"), USER_CONFIG)

    def test_init_starts_no_program_that_a_folder_names(self):
        clone = Path(self.root, "base", "clone")
        clone.mkdir(parents=True)
        started = Path(self.root, "started")
        plant_hook(self.root, "program", str(started))
        program = Path(self.root, "hooks", "program")
        _, repo = origin_and_repo(self.root)
        signed = git(repo, "cat-file", "commit", "HEAD").replace(
            "\n\n",
            "\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n -----END PGP SIGNATURE-----\n\n",
            1,
        )
        Path(self.root, "signed").write_text(f"{signed}\n", encoding="utf-8")
        made = git(repo, "hash-object", "-t", "commit", "-w", f"{self.root}/signed")
        git(repo, "update-ref", "HEAD", made)
        bare = clone / "tests" / "sample"
        git(self.root, "clone", "-q", "--bare", repo, str(bare))
        git(str(bare), "config", "log.showSignature", "true")
        git(str(bare), "config", "gpg.program", str(program))
        git(str(bare), "log", "-1")
        self.assertTrue(started.exists())
        started.unlink()

        code, out = self._run("init")

        self.assertEqual((code, started.exists()), (0, False), out)
        self.assertIn("clone/tests/sample", out)

    def test_init_without_the_folder_of_the_repositories_fails(self):
        config = f"directories:\n  repositories: {self.root}/missing\n"
        self.path.write_text(config, encoding="utf-8")
        err = io.StringIO()

        with (
            patch.object(cli, "USER_CONFIG_PATH", str(self.path)),
            patch("sys.argv", ["pkgmgr", "config", "init"]),
            redirect_stdout(io.StringIO()),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            cli.main()

        self.assertEqual(raised.exception.code, 1)
        self.assertIn(f"{self.root}/missing", err.getvalue())
        self.assertIn("pkgmgr config edit", err.getvalue())
        self.assertEqual(self.path.read_text(encoding="utf-8"), config)


class ConfigEditOfABrokenFileTests(unittest.TestCase):
    def setUp(self):
        self.root = isolated_root(self, {})
        self.path = Path(self.root, "pkgmgr", "config.yaml")

    def _edit(self):
        with (
            patch.object(cli, "USER_CONFIG_PATH", str(self.path)),
            patch("sys.argv", ["pkgmgr", "config", "edit"]),
            patch("subprocess.call", return_value=0) as editor,
        ):
            cli.main()
        return editor

    def test_the_editor_opens_a_file_pkgmgr_cannot_read(self):
        self.path.parent.mkdir()
        self.path.write_text("repositories: [\n", encoding="utf-8")

        self._edit().assert_called_once_with(["nano", str(self.path)])

    def test_a_config_directory_on_a_missing_disk_is_reported(self):
        self.path.parent.symlink_to(Path(self.root, "unmounted"))

        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            self._edit()

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("missing target", err.getvalue())


if __name__ == "__main__":
    unittest.main()
