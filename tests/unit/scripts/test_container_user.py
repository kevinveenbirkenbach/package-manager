from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.support.programs import fake_programs

ROOT = Path(__file__).resolve().parents[3]


class ContainerUserTests(unittest.TestCase):
    def _bash(self, script: str, *args: str) -> None:
        subprocess.run(
            ["/bin/bash", str(ROOT / "scripts/test/container" / script), *args],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )

    def test_the_suites_run_through_the_normal_user(self) -> None:
        skips_are_red = '[ "${TESTS_MUST_RUN}" = 1 ]'
        calls = fake_programs(self, {"nix": skips_are_red, "bash": ""})
        given = {"TEST_PATTERN": "test_*.py", "TESTS_MUST_RUN": ""}
        with patch.dict("os.environ", given):
            self._bash("unittest.sh", "tests/unit")
        safe_directory, nix = calls()
        self.assertEqual(
            safe_directory, ["bash", "scripts/test/container/safe-directory.sh"]
        )
        command = nix[nix.index("-c") + 1 :]
        self.assertEqual(
            command[:3], ["bash", "scripts/test/container/normal-user.sh", "python3"]
        )
        self.assertIn("tests/unit", command)

    def test_a_red_suite_gives_its_exit_code(self) -> None:
        fake_programs(self, {"nix": "exit 3", "bash": ""})
        given = patch.dict("os.environ", {"TEST_PATTERN": "test_*.py"})
        with given, self.assertRaises(subprocess.CalledProcessError) as red:
            self._bash("unittest.sh", "tests/unit")
        self.assertEqual(red.exception.returncode, 3)

    def test_the_command_runs_as_nix_in_a_home_of_its_own(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        home = scratch.name
        calls = fake_programs(
            self,
            {"mktemp": f"echo '{home}'", "bash": "", "chown": "", "setpriv": ""},
        )
        programs = os.environ["PATH"]
        inherited = f"/root/.nix-profile/bin:{programs}:/root/bin"
        with patch.dict("os.environ", {"PATH": inherited}):
            self._bash("normal-user.sh", "python3", "-V")
        by_name = {call[0]: call[1:] for call in calls()}
        self.assertEqual(by_name["chown"], ["-R", "nix:", home])
        self.assertEqual(
            by_name["setpriv"][:5],
            ["--reuid", "nix", "--regid", "nixbld", "--init-groups"],
        )
        self.assertEqual(by_name["setpriv"][5:8], ["env", "-u", "NIX_CONFIG"])
        self.assertIn(f"HOME={home}", by_name["setpriv"])
        self.assertIn(f"TMPDIR={home}", by_name["setpriv"])
        self.assertIn(f"PATH={programs}", by_name["setpriv"])
        self.assertEqual(by_name["setpriv"][-2:], ["python3", "-V"])


if __name__ == "__main__":
    unittest.main()
