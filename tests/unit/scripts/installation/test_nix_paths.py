from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support.programs import fake_programs

SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"
PROGRAM = Path(__file__).with_name("fakes") / "nix_paths.sh"


class NixPathTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.lib = self.root / "lib"
        shutil.copytree(SCRIPTS / "nix" / "lib", self.lib)
        self.account = self.root / "accounts" / "nix"
        self.home = self.root / "mine"
        for script in self.lib.glob("*.sh"):
            text = script.read_text(encoding="utf-8")
            for place, moved in (
                ("/home/nix", str(self.account)),
                ("/nix/var/nix", str(self.root / "store")),
                ("/usr/local/bin/nix", str(self.root / "missing")),
                ("/usr/sbin/nix", str(self.root / "missing")),
                ("/usr/bin/nix", str(self.root / "missing")),
                (" /bin/nix", f" {self.root / 'missing'}"),
            ):
                text = text.replace(place, moved)
            script.write_text(text, encoding="utf-8")
        self.profile = self.account / ".nix-profile" / "bin"
        self.mine = [self.home / ".nix-profile" / "bin", self.home / ".local" / "bin"]
        bash = shutil.which("bash")
        readlink = shutil.which("readlink")
        self.calls = fake_programs(self, {"tool": ""})
        self.system = os.environ["PATH"]
        Path(self.system, "bash").symlink_to(bash)
        Path(self.system, "readlink").symlink_to(readlink)

    def _fill(self, *folders: Path) -> None:
        for folder in folders:
            folder.mkdir(parents=True)
            for name in ("nix", "tool"):
                Path(folder, name).touch(0o755)

    def _call(self, name: str, container: str, uid: int) -> list[str]:
        return subprocess.run(
            ["bash", str(PROGRAM), str(self.lib), container, str(uid), name],
            env={"PATH": self.system, "HOME": str(self.home)},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()

    def test_an_account_called_nix_brings_nothing_to_a_computer(self) -> None:
        self._fill(self.profile)

        for uid in (0, 1000):
            with self.subTest(uid=uid):
                tool = str(Path(self.system, "tool"))
                self.assertEqual(self._call("answers", "no", uid), [tool, self.system])

    def test_a_container_finds_its_nix_behind_the_programs_of_the_system(self) -> None:
        self._fill(self.profile)

        nix, tool, path = self._call("answers", "yes", 0)

        self.assertEqual(nix, str(self.profile / "nix"))
        self.assertEqual(tool, str(Path(self.system, "tool")))
        self.assertEqual(path, f"{self.system}:{self.profile}")

    def test_the_folders_of_a_home_come_behind_those_of_the_system(self) -> None:
        self._fill(*self.mine)

        for uid, folders in ((1000, self.mine), (0, self.mine[:1])):
            with self.subTest(uid=uid):
                nix, tool, path = self._call("answers", "no", uid)

                self.assertEqual(nix, str(self.mine[0] / "nix"))
                self.assertEqual(tool, str(Path(self.system, "tool")))
                self.assertEqual(path, ":".join([self.system, *map(str, folders)]))

    def test_a_private_folder_stays_private_behind_a_link(self) -> None:
        private = self.root / "private"
        private.mkdir(mode=0o700)
        self.account.mkdir(parents=True)
        (self.account / ".nix-profile").symlink_to(private)
        Path(self.system, "chmod").symlink_to("/bin/chmod")

        self._call("ensure_container_profile_perms", "yes", 0)

        self.assertEqual(private.stat().st_mode & 0o777, 0o700)


if __name__ == "__main__":
    unittest.main()
