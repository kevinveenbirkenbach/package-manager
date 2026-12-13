from __future__ import annotations

import os
import tempfile
import types
import unittest
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
