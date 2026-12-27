from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support.programs import needs_programs

LIB = Path(__file__).resolve().parents[2] / "scripts" / "nix" / "lib"
BOOTSTRAP = (
    "set -euo pipefail; NIX_INSTALL_URL=$2; "
    'source "$1/bootstrap_config.sh"; source "$1/install.sh"; '
    '[[ -z "$3" ]] || NIX_INSTALL_SHA256=$3; install_nix_with_retry no-daemon'
)
INSTALLER = "echo the installer ran with $1\n"


@needs_programs("curl")
class NixInstallerChecksumTests(unittest.TestCase):
    def _install(self, checksum: str) -> subprocess.CompletedProcess[str]:
        """
        Args:
            checksum: the expected SHA-256 of the installer; empty for the one of
                the release that the scripts name.
        """
        with tempfile.TemporaryDirectory() as tmp:
            installer = Path(tmp, "install")
            installer.write_text(INSTALLER, encoding="utf-8")
            return subprocess.run(
                ["bash", "-c", BOOTSTRAP, "bash", LIB, installer.as_uri(), checksum],
                capture_output=True,
                text=True,
                check=False,
            )

    def test_the_expected_installer_runs(self) -> None:
        result = self._install(hashlib.sha256(INSTALLER.encode()).hexdigest())

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("the installer ran with --no-daemon", result.stdout)

    def test_a_wrong_installer_is_named_and_not_run(self) -> None:
        for checksum in ("0" * 64, "no checksum", ""):
            with self.subTest(checksum=checksum):
                result = self._install(checksum)

                self.assertEqual(result.returncode, 1)
                self.assertNotIn("the installer ran", result.stdout)
                *_, last = result.stderr.splitlines()
                self.assertRegex(last, r"/install is not the installer .* is not run")

    def test_an_installer_that_cannot_be_loaded_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp, "missing").as_uri()
            result = subprocess.run(
                ["bash", "-c", BOOTSTRAP, "bash", LIB, missing, ""],
                env={**os.environ, "NIX_DOWNLOAD_MAX_TIME": "1"},
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 1)
        self.assertIn(f"could not be loaded from {missing}", result.stderr)


if __name__ == "__main__":
    unittest.main()
