from __future__ import annotations

import io
import os
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import yaml

from pkgmgr.cli.commands import config as config_cmd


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
        args = types.SimpleNamespace(subcommand="delete", all=False, identifiers=["x"])
        ctx = types.SimpleNamespace(user_config_path=os.path.join(link, "config.yaml"))

        with (
            patch.object(config_cmd, "save_user_config") as save,
            self.assertRaises(FileNotFoundError),
        ):
            config_cmd.handle_config(args, ctx)

        save.assert_not_called()


class ConfigEntryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "config.yaml")
        self.entry = {
            "provider": "github.com",
            "account": "alice",
            "repository": "demo",
            "alias": "dm",
        }
        self.shipped = {
            "provider": "github.com",
            "account": "alice",
            "repository": "shipped",
        }
        with open(self.path, "w", encoding="utf-8") as handle:
            yaml.safe_dump({"repositories": [self.entry]}, handle)

    def _run(self, subcommand: str, identifiers: list[str], **options):
        args = types.SimpleNamespace(
            subcommand=subcommand,
            all=options.pop("all", False),
            identifiers=identifiers,
            preview=options.pop("preview", False),
            **options,
        )
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(err):
            try:
                config_cmd.handle_config(
                    args,
                    types.SimpleNamespace(
                        user_config_path=self.path,
                        all_repositories=[self.entry, self.shipped],
                    ),
                )
            except SystemExit as exit_:
                code = exit_.code
        return code, out.getvalue(), err.getvalue()

    def _entries(self) -> list[dict]:
        with open(self.path, encoding="utf-8") as handle:
            return yaml.safe_load(handle)["repositories"]

    def test_delete_removes_the_named_entry(self):
        code, _out, _err = self._run("delete", ["dm"])

        self.assertEqual(code, 0)
        self.assertEqual(self._entries(), [])

    def test_a_dry_run_delete_keeps_the_entry_and_takes_no_lock(self):
        with patch.object(config_cmd, "user_config_lock") as lock:
            code, out, _err = self._run("delete", ["dm"], preview=True)

        self.assertEqual(code, 0)
        self.assertEqual(self._entries(), [self.entry])
        self.assertTrue(out.strip())
        lock.assert_not_called()

    def test_delete_without_an_identifier_is_a_usage_error_on_stderr(self):
        for options in ({}, {"all": True}):
            with self.subTest(options=options):
                code, out, err = self._run("delete", [], **options)

                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertTrue(err.strip())
                self.assertEqual(self._entries(), [self.entry])

    def test_delete_of_an_unknown_identifier_fails_and_keeps_the_file(self):
        code, out, err = self._run("delete", ["missing"])

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertTrue(err.strip())
        self.assertEqual(self._entries(), [self.entry])

    def test_ignore_sets_the_flag(self):
        code, _out, _err = self._run("ignore", ["dm"], set="true")

        self.assertEqual(code, 0)
        self.assertIs(self._entries()[0]["ignore"], True)

    def test_a_dry_run_ignore_leaves_the_flag_alone(self):
        code, out, _err = self._run("ignore", ["dm"], set="true", preview=True)

        self.assertEqual(code, 0)
        self.assertNotIn("ignore", self._entries()[0])
        self.assertTrue(out.strip())

    def test_ignore_of_an_unknown_identifier_fails_on_stderr(self):
        code, out, err = self._run("ignore", ["missing"], set="true")

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertTrue(err.strip())

    def test_show_of_an_unknown_identifier_fails_on_stderr(self):
        code, out, err = self._run("show", ["missing"])

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertTrue(err.strip())

    def test_show_of_an_entry_from_the_defaults_prints_no_entry_and_succeeds(self):
        code, out, err = self._run("show", ["shipped"])

        self.assertEqual(code, 0)
        self.assertEqual(out, "")
        self.assertTrue(err.strip())

    def test_a_user_config_that_is_a_list_fails_without_a_traceback(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            yaml.safe_dump([self.entry], handle)

        for subcommand, options in (("show", {}), ("delete", {})):
            with self.subTest(subcommand=subcommand):
                code, out, err = self._run(subcommand, ["dm"], **options)

                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertTrue(err.strip())

    def test_show_prints_the_named_entry(self):
        code, out, _err = self._run("show", ["dm"])

        self.assertEqual(code, 0)
        self.assertIn("github.com/alice/demo", out)


if __name__ == "__main__":
    unittest.main()
