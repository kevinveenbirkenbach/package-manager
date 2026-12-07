import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pkgmgr
from pkgmgr.core.version.own import own_version

SOURCE_ROOT = str(Path(pkgmgr.__file__).resolve().parents[1])


def _pkgmgr_version(*arguments: str) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as outside:
        return subprocess.run(
            [sys.executable, "-m", "pkgmgr", "version", *arguments],
            cwd=outside,
            env={**os.environ, "PYTHONPATH": SOURCE_ROOT},
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )


class TestVersionOutsideRepository(unittest.TestCase):
    def test_prints_only_its_own_version(self):
        result = _pkgmgr_version()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"{own_version(pkgmgr.__file__)}\n")

    def test_json_names_version_and_features(self):
        result = _pkgmgr_version("--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["version"], own_version(pkgmgr.__file__))
        self.assertTrue(all(isinstance(feature, str) for feature in report["features"]))


if __name__ == "__main__":
    unittest.main()
