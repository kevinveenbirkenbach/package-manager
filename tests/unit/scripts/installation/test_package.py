from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

INSTALLATION = Path(__file__).resolve().parents[4] / "scripts" / "installation"
STEP = Path(__file__).with_name("fakes") / "step.sh"
INSTALLED = "/usr/bin/pkgmgr"


class PackageTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.script = root / "installation" / "package.sh"
        self.pkgmgr = root / "pkgmgr"
        shutil.copytree(INSTALLATION, self.script.parent)
        self.script.write_text(
            self.script.read_text(encoding="utf-8").replace(
                INSTALLED, str(self.pkgmgr)
            ),
            encoding="utf-8",
        )
        (root / "nix").mkdir()
        distributions = self.script.parent.glob("*/package.sh")
        for place in (*distributions, root / "nix" / "init.sh", self.pkgmgr):
            shutil.copy2(STEP, place)
            place.chmod(0o700)

    def _install(self, fails: str, **given: str) -> tuple[int, list[str], str]:
        """
        Args:
            fails: the file name of the step that fails; empty for none.
            given: more environment variables.

        Returns:
            The exit code, the steps in their order and what stderr says.
        """
        result = subprocess.run(
            ["bash", str(self.script)],
            env={**os.environ, "FAILS": fails, **given},
            capture_output=True,
            text=True,
            check=False,
        )
        lines = result.stdout.splitlines()
        steps = [line[6:].strip() for line in lines if line.startswith("step: ")]
        return result.returncode, steps, result.stderr

    def test_nix_is_set_up_after_the_package_and_then_pkgmgr_starts(self) -> None:
        self.assertEqual(
            self._install(""), (0, ["package.sh", "init.sh", "pkgmgr --version"], "")
        )

    def test_a_failed_set_up_of_nix_says_what_to_type(self) -> None:
        code, steps, said = self._install(fails="init.sh")

        self.assertEqual((code, steps), (1, ["package.sh", "init.sh"]))
        self.assertIn("The package is installed", said)
        self.assertIn("sudo make install", said)

    def test_nix_is_not_set_up_for_a_package_that_failed(self) -> None:
        self.assertEqual(self._install(fails="package.sh"), (1, ["package.sh"], ""))

    def test_a_pkgmgr_that_does_not_start_fails_the_installation(self) -> None:
        self.assertEqual(self._install(fails="pkgmgr")[0], 1)

    def test_an_image_is_built_without_the_first_start(self) -> None:
        self.assertEqual(
            self._install("", PKGMGR_BUILDS_IMAGE="1"),
            (0, ["package.sh", "init.sh"], ""),
        )


if __name__ == "__main__":
    unittest.main()
