from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser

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
        self,
        identifiers: list[str],
        system: bool,
        everything: bool = False,
        string: str = "",
    ) -> SimpleNamespace:
        return SimpleNamespace(
            command="update",
            identifiers=identifiers,
            all=everything,
            category=[],
            string=string,
            tag=[],
            preview=False,
            quiet=False,
            system=system,
            no_verification=False,
            dependencies=False,
            clone_mode="ssh",
            silent=False,
            jobs=1,
        )

    def test_a_name_or_filter_that_matches_nothing_fails_without_an_update(self):
        for identifiers, string, expected in ((["nope"], "", 2), ([], "nope", 1)):
            for system in (False, True):
                stderr = io.StringIO()
                args = self._args(identifiers, system, string=string)
                with (
                    self.subTest(string=string, system=system),
                    patch(MANAGER) as manager,
                ):
                    with (
                        redirect_stderr(stderr),
                        self.assertRaises(SystemExit) as raised,
                    ):
                        dispatch_command(args, self._ctx())
                    self.assertEqual(raised.exception.code, expected)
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

    def test_the_limit_is_an_option_with_the_number_of_cpus_as_default(self):
        for cpus, options, expected in (
            (3, [], 3),
            (64, [], 8),
            (None, [], 4),
            (3, ["--jobs", "5"], 5),
            (3, ["-j", "1"], 1),
        ):
            with (
                self.subTest(cpus=cpus, options=options),
                patch("os.cpu_count", return_value=cpus),
                patch(MANAGER) as manager,
            ):
                parser = create_parser("pkgmgr")
                args = parser.parse_args(["update", "--system", "--all", *options])
                dispatch_command(args, self._ctx())
                manager.assert_called_once_with(expected)


if __name__ == "__main__":
    unittest.main()
