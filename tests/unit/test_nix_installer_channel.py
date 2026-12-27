from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

from tests.support.programs import needs_programs

LIB = Path(__file__).resolve().parents[2] / "scripts" / "nix" / "lib"
FAKES = Path(__file__).with_name("scripts") / "installation" / "fakes"
INSTALLER = FAKES / "installer.sh"


@needs_programs("curl")
class NixInstallerChannelTests(unittest.TestCase):
    def _options(self, user: str, **given: str) -> str:
        """
        Args:
            user: who runs the installer of Nix, empty for the current user.
            given: more environment variables.

        Returns:
            The options that the installer gets.
        """
        said = subprocess.run(
            ["bash", FAKES / "install_nix.sh", LIB, INSTALLER.as_uri(), user],
            env={**os.environ, **given},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return said.rpartition("options: ")[2].strip()

    def test_only_an_image_goes_without_the_channel_that_nix_adds(self) -> None:
        for user in ("", "nix"):
            with self.subTest(user=user):
                self.assertEqual(self._options(user), "--no-daemon")
                self.assertEqual(
                    self._options(user, PKGMGR_BUILDS_IMAGE="1"),
                    "--no-daemon --no-channel-add",
                )


if __name__ == "__main__":
    unittest.main()
