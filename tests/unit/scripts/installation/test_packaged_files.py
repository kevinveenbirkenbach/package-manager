from __future__ import annotations

import os
import shutil
import stat
import subprocess
import unittest
from pathlib import Path

from tests.support.git_sandbox import git, isolated_root
from tests.support.programs import needs_programs

PROJECT = Path(__file__).resolve().parents[4]
FAKES = Path(__file__).with_name("fakes")
PROGRAMS = [
    "apt-get",
    "chown",
    "dpkg-buildpackage",
    "id",
    "makepkg",
    "pacman",
    "rpm",
    "rpmbuild",
    "runuser",
]


@needs_programs("git", "rsync", "tar")
class PackagedFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(isolated_root(self, {}))
        self.checkout = self.root / "checkout"
        for folder in ("scripts/installation", "packaging"):
            shutil.copytree(PROJECT / folder, self.checkout / folder)
        for script in (self.checkout / "scripts/installation").glob("*/package.sh"):
            text = script.read_text(encoding="utf-8")
            for place in ("/root/", "/var/lib/apt/"):
                text = text.replace(place, f"{self.root}{place}")
            script.write_text(text, encoding="utf-8")
        (self.checkout / "gone.txt").touch()
        git(str(self.checkout), "init", "-q")
        git(str(self.checkout), "add", ".")
        (self.checkout / "gone.txt").unlink()
        (self.checkout / ".env").touch()
        programs = self.root / "programs"
        programs.mkdir()
        for name in PROGRAMS:
            shutil.copy2(FAKES / "build.sh", programs / name)
        self.env = {
            **os.environ,
            "PATH": f"{programs}:{os.environ['PATH']}",
            "SEEN": str(self.root / "seen"),
            "INSTALLED": str(self.root / "installed"),
        }

    def _packaged(self, distribution: str) -> list[str]:
        """
        Args:
            distribution: the folder below scripts/installation.

        Returns:
            The files that the program building its package finds.
        """
        script = self.checkout / "scripts/installation" / distribution / "package.sh"
        result = subprocess.run(
            ["bash", str(script)],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return (self.root / "seen").read_text(encoding="utf-8").splitlines()

    def test_a_package_holds_only_files_that_git_tracks(self) -> None:
        for name in ("arch", "debian", "ubuntu", "fedora", "centos"):
            with self.subTest(distribution=name):
                packaged = self._packaged(name)

                self.assertIn("./scripts/installation/package.sh", packaged)
                self.assertNotIn("./.env", packaged)
                self.assertFalse([path for path in packaged if ".git/" in path])

    def test_debian_finds_its_rules_where_it_looks(self) -> None:
        for name in ("debian", "ubuntu"):
            with self.subTest(distribution=name):
                self.assertIn("./debian/rules", self._packaged(name))

    def test_sources_without_git_are_packaged_whole(self) -> None:
        shutil.rmtree(self.checkout / ".git")

        for name in ("arch", "debian", "fedora"):
            with self.subTest(distribution=name):
                self.assertIn("./.env", self._packaged(name))

    def test_the_rpm_of_this_build_is_installed(self) -> None:
        older = self.root / "root/rpmbuild/RPMS"
        for folder in ("aarch64", "noarch", "x86_64"):
            (older / folder).mkdir(parents=True)
            for number in range(9):
                rpm = older / folder / f"package-manager-1.{number}.rpm"
                rpm.write_text("old\n", encoding="utf-8")

        for name in ("fedora", "centos"):
            with self.subTest(distribution=name):
                self._packaged(name)

                installed = (self.root / "installed").read_text(encoding="utf-8")
                self.assertEqual(installed, "new\n")

    def test_the_arch_package_takes_tracked_files_and_is_closed_to_others(self) -> None:
        for name in ("scripts/launcher.sh", "scripts/nix/init.sh"):
            place = self.checkout / name
            place.parent.mkdir(exist_ok=True)
            place.touch()
        git(str(self.checkout), "add", "scripts")
        subprocess.run(["chmod", "-R", "a+rwX", str(self.checkout)], check=True)
        build = [FAKES / "pkgbuild.sh", self.checkout / "packaging/arch", self.root]

        subprocess.run(build, env=self.env, check=True)

        packaged = list((self.root / "pkg").rglob("*"))
        self.assertIn("launcher.sh", [path.name for path in packaged])
        with self.subTest("tracked files"):
            self.assertNotIn(".env", [path.name for path in packaged])
        with self.subTest("closed to others"):
            shared = stat.S_IWGRP | stat.S_IWOTH
            self.assertFalse(
                [path for path in packaged if path.stat().st_mode & shared],
            )


if __name__ == "__main__":
    unittest.main()
