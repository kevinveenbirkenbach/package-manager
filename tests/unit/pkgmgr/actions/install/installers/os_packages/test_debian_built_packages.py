from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.install.installers.os_packages.debian_control import (
    DebianControlInstaller,
)

MODULE = "pkgmgr.actions.install.installers.os_packages.debian_control"
BUILT = "demo_1.10-1_all.deb"


class TestDebianBuiltPackages(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.account = Path(tmp.name)
        self.repo = self.account / "demo"
        (self.repo / "debian").mkdir(parents=True)
        (self.repo / "debian" / "control").write_text("Source: demo\n")
        for name in (BUILT, "demo_1.9-1_all.deb", "sibling_0.1-1_all.deb"):
            (self.account / name).write_bytes(b"")

    def _installed(self) -> list[str]:
        commands: list[str] = []
        ctx = SimpleNamespace(repo_dir=str(self.repo), preview=False)
        with (
            patch(
                f"{MODULE}.run_command",
                side_effect=lambda cmd, **_: commands.append(cmd),
            ),
            patch(f"{MODULE}.shutil.which", return_value="/usr/bin/tool"),
            redirect_stdout(io.StringIO()),
        ):
            DebianControlInstaller().run(ctx)
        return [
            word
            for command in commands
            if " dpkg -i " in f" {command} "
            for word in command.split()
            if word.endswith(".deb")
        ]

    def test_only_the_packages_of_this_build_are_installed(self) -> None:
        (self.repo / "debian" / "files").write_text(
            f"{BUILT} utils optional\ndemo_1.10-1_amd64.buildinfo utils optional\n"
        )

        self.assertEqual(self._installed(), [BUILT])

    def test_a_build_without_packages_installs_nothing(self) -> None:
        self.assertEqual(self._installed(), [])


if __name__ == "__main__":
    unittest.main()
