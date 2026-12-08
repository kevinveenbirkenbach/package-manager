import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import pkgmgr
from pkgmgr import cli
from pkgmgr.core.version.own import own_version


def _pkgmgr_version(*arguments: str) -> str:
    stdout = io.StringIO()
    cwd = os.getcwd()
    with (
        tempfile.TemporaryDirectory() as outside,
        patch("pkgmgr.cli.load_config", return_value={"repositories": []}),
        patch("sys.argv", ["pkgmgr", "version", *arguments]),
        redirect_stdout(stdout),
    ):
        os.chdir(outside)
        try:
            cli.main()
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


if __name__ == "__main__":
    unittest.main()
