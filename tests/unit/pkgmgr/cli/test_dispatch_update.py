from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command

MANAGER = "pkgmgr.actions.update.UpdateManager"


class UpdateEmptySelectionTests(unittest.TestCase):
    def _ctx(self) -> CLIContext:
        return CLIContext(
            config_merged={},
            repositories_base_dir="/base/dir",
            all_repositories=[],
            binaries_dir="/bin/dir",
            user_config_path="~/.config/pkgmgr/config.yaml",
        )

    def _args(
        self, identifiers: list[str], system: bool, everything: bool = False
    ) -> SimpleNamespace:
        return SimpleNamespace(
            command="update",
            identifiers=identifiers,
            all=everything,
            category=[],
            string="",
            tag=[],
            preview=False,
            quiet=False,
            system=system,
            no_verification=False,
            dependencies=False,
            clone_mode="ssh",
            silent=False,
        )

    def test_an_identifier_that_matches_nothing_fails_without_an_update(self):
        with patch(MANAGER) as manager:
            stderr = io.StringIO()
            with redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                dispatch_command(self._args(["nope"], system=False), self._ctx())
        self.assertEqual(raised.exception.code, 1)
        self.assertNotEqual(stderr.getvalue(), "")
        manager.return_value.run.assert_not_called()

    def test_an_unknown_identifier_fails_before_the_system_update(self):
        with patch(MANAGER) as manager:
            stderr = io.StringIO()
            with redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                dispatch_command(self._args(["nope"], system=True), self._ctx())
        self.assertEqual(raised.exception.code, 1)
        self.assertNotEqual(stderr.getvalue(), "")
        manager.return_value.run.assert_not_called()

    def test_the_system_update_runs_without_a_repository(self):
        with patch(MANAGER) as manager:
            dispatch_command(self._args([], system=True), self._ctx())
        manager.return_value.run.assert_called_once()
        self.assertTrue(manager.return_value.run.call_args.kwargs["system_update"])

    def test_the_system_update_runs_with_all_and_no_repository(self):
        with patch(MANAGER) as manager:
            dispatch_command(self._args([], system=True, everything=True), self._ctx())
        manager.return_value.run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
