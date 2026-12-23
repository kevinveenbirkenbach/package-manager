from __future__ import annotations

import io
import shlex
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

from pkgmgr.actions.install.installers.os_packages.debian_control import (
    DebianControlInstaller,
)
from tests.support.git_sandbox import isolated_root
from tests.support.programs import fake_programs

BUILT = "demo_1.10-1_all.deb"
BUILD = [
    ["sudo", "apt-get", "update"],
    ["sudo", "apt-get", "build-dep", "-y", "./"],
    ["dpkg-buildpackage", "-b", "-us", "-uc"],
]


class TestDebianBuiltPackages(unittest.TestCase):
    def setUp(self) -> None:
        self.account = Path(isolated_root(self, {}))
        self.repo = self.account / "demo"
        (self.repo / "debian").mkdir(parents=True)
        (self.repo / "debian" / "control").write_text("Source: demo\n")
        for name in (BUILT, "demo_1.9-1_all.deb", "sibling_0.1-1_all.deb"):
            (self.account / name).write_bytes(b"")

    def _install(self, *recorded: str) -> list[list[str]]:
        """
        Args:
            recorded: the files that the build names in debian/files.

        Returns:
            The programs that were called.
        """
        names = " ".join(shlex.quote(name) for name in recorded)
        build = f"printf '%s utils optional\\n' {names} > debian/files" if names else ""
        calls = fake_programs(
            self, {"sudo": "", "apt-get": "", "dpkg-buildpackage": build}
        )
        with redirect_stdout(io.StringIO()):
            DebianControlInstaller().run(
                SimpleNamespace(repo_dir=str(self.repo), preview=False)
            )
        return calls()

    def test_only_the_packages_of_this_build_are_installed(self) -> None:
        self.assertEqual(
            self._install(BUILT, "demo_1.10-1_amd64.buildinfo"),
            [*BUILD, ["sudo", "dpkg", "-i", f"./{BUILT}"]],
        )

    def test_a_build_without_packages_installs_nothing(self) -> None:
        self.assertEqual(self._install(), BUILD)

    def test_a_file_name_is_never_taken_for_a_command_or_an_option(self) -> None:
        names = ["-demo_1.0_all.deb", "a;:>injected;.deb"]

        self.assertEqual(
            self._install(*names),
            [*BUILD, ["sudo", "dpkg", "-i", *(f"./{name}" for name in names)]],
        )
        self.assertFalse((self.account / "injected").exists())


if __name__ == "__main__":
    unittest.main()
