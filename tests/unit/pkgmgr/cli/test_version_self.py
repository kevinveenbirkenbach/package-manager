from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import pkgmgr.cli
from pkgmgr.core.version.own import own_version

NO_REPOSITORIES = {"repositories": []}


def _pkgmgr_version(*arguments: str) -> str:
    return _pkgmgr("version", *arguments, config=NO_REPOSITORIES)


def _pkgmgr(*argv: str, config: dict | Exception) -> str:
    stdout = io.StringIO()
    cwd = os.getcwd()
    loaded = (
        {"side_effect": config}
        if isinstance(config, Exception)
        else {"return_value": config}
    )
    with (
        tempfile.TemporaryDirectory() as outside,
        patch("pkgmgr.cli.load_config", **loaded),
        patch("sys.argv", ["pkgmgr", *argv]),
        redirect_stdout(stdout),
    ):
        os.chdir(outside)
        try:
            pkgmgr.cli.main()
        finally:
            os.chdir(cwd)
    return stdout.getvalue()


class TestVersionOutsideRepository(unittest.TestCase):
    def test_prints_only_its_own_version(self):
        self.assertEqual(_pkgmgr_version(), f"{own_version(pkgmgr.__file__)}\n")

    def test_json_names_version_and_features(self):
        report = json.loads(_pkgmgr_version("--json"))
        self.assertEqual(report["version"], own_version(pkgmgr.__file__))
        self.assertTrue(all(isinstance(feature, str) for feature in report["features"]))

    def test_json_stays_json_with_an_unmatched_identifier(self):
        report = json.loads(_pkgmgr_version("--json", "no-such-repository"))
        self.assertEqual(report["version"], own_version(pkgmgr.__file__))


class TestVersionFlag(unittest.TestCase):
    def test_version_flag_prints_its_own_version_without_reading_the_config(self):
        unreadable = PermissionError("config not readable")
        self.assertEqual(
            _pkgmgr("--version", config=unreadable),
            f"{own_version(pkgmgr.__file__)}\n",
        )

    def test_version_flag_json_lists_the_release_features(self):
        report = json.loads(_pkgmgr("--version", "--json", config=NO_REPOSITORIES))
        self.assertEqual(report["version"], own_version(pkgmgr.__file__))
        self.assertLessEqual({"release-cwd", "expect-tree"}, set(report["features"]))

    def test_json_before_the_command_without_version_is_a_usage_error(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exit_:
            _pkgmgr("--json", "list", config=NO_REPOSITORIES)
        self.assertEqual(exit_.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
