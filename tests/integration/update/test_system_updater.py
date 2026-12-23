from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.update.os_release import OSReleaseInfo
from pkgmgr.actions.update.system_updater import SystemUpdater
from tests.support.programs import fake_programs


class SystemUpdaterTests(unittest.TestCase):
    def _update(self, distribution: str, programs: str) -> list[str]:
        """
        Args:
            distribution: the ID of /etc/os-release.
            programs: the installed programs, separated by spaces.

        Returns:
            The command lines of the update.
        """
        calls = fake_programs(self, dict.fromkeys(programs.split(), ""))
        release = OSReleaseInfo(id=distribution)
        with (
            patch.object(OSReleaseInfo, "load", return_value=release),
            redirect_stdout(io.StringIO()),
        ):
            SystemUpdater().run(preview=False)
        return [" ".join(call) for call in calls()]

    def test_each_distribution_is_updated_with_its_own_tools(self) -> None:
        apt = "sudo DEBIAN_FRONTEND=noninteractive apt-get"
        for distribution, programs, expected in (
            ("arch", "sudo yay pacman", ["sudo -u aur_builder yay -Syu --noconfirm"]),
            ("arch", "sudo pacman", ["sudo pacman -Syu --noconfirm"]),
            ("debian", "sudo apt-get", [f"{apt} update -y", f"{apt} -y dist-upgrade"]),
            ("fedora", "sudo dnf", ["sudo dnf -y upgrade"]),
            ("fedora", "sudo microdnf", ["sudo microdnf -y upgrade"]),
            ("nixos", "nix", ["nix profile upgrade .*"]),
        ):
            with self.subTest(programs=programs):
                self.assertEqual(self._update(distribution, programs), expected)


if __name__ == "__main__":
    unittest.main()
