from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

from tests.support.programs import fake_programs

ROOT = Path(__file__).resolve().parents[3]


class HostSuiteTests(unittest.TestCase):
    def test_a_suite_gets_all_that_its_tests_import_and_no_token(self) -> None:
        tools = os.environ["PATH"]
        names = ("GH_TOKEN", "GITHUB_TOKEN", "NIX_CONFIG", "PKGMGR_PYPI_TOKEN")
        tokens = dict.fromkeys(names, "secret")
        calls = fake_programs(self, {"python3": "! env | grep -q secret"})
        subprocess.run(
            ["/bin/bash", "scripts/test/test-host.sh", "tests/integration"],
            cwd=ROOT,
            env={
                **os.environ,
                **tokens,
                "PATH": f"{os.environ['PATH']}{os.pathsep}{tools}",
            },
            check=True,
            capture_output=True,
        )
        made = [call[2:] for call in calls() if call[1] == "-m"]
        self.assertEqual([call[0] for call in made], ["venv", "pip", "tests.run"])
        self.assertRegex(" ".join(made[1]), r" tomli==\S+ setuptools>=")
        self.assertEqual(made[2][1:4], ["discover", "-s", "tests/integration"])


if __name__ == "__main__":
    unittest.main()
