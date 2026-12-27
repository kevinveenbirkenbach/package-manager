import io
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.install.context import RepoContext
from pkgmgr.actions.install.installers.os_packages.rpm_spec import (
    RpmSpecInstaller,
)
from tests.support.git_sandbox import isolated_root
from tests.support.programs import fake_programs

BUILT = "demo-1.0-1.noarch.rpm"


class TestRpmSpecInstaller(unittest.TestCase):
    def setUp(self):
        self.repo = {"name": "repo"}
        self.ctx = RepoContext(
            repo=self.repo,
            identifier="id",
            repo_dir="/tmp/repo",
            repositories_base_dir="/tmp",
            bin_dir="/bin",
            all_repos=[self.repo],
            no_verification=False,
            preview=False,
            quiet=False,
            clone_mode="ssh",
            update_dependencies=False,
        )
        self.installer = RpmSpecInstaller()

    @patch("glob.glob", return_value=["/tmp/repo/test.spec"])
    @patch("shutil.which")
    def test_supports_true(self, mock_which, mock_glob):
        """
        supports() should return True when:
        - rpmbuild is available, and
        - at least one of dnf/yum/yum-builddep is available, and
        - a *.spec file is present in the repo.
        """

        def which_side_effect(name):
            if name == "rpmbuild":
                return "/usr/bin/rpmbuild"
            if name == "dnf":
                return "/usr/bin/dnf"
            return None

        mock_which.side_effect = which_side_effect

        self.assertTrue(self.installer.supports(self.ctx))

    @patch("glob.glob", return_value=[])
    @patch("shutil.which")
    def test_supports_false_missing_spec(self, mock_which, mock_glob):
        """
        supports() should return False if no *.spec file is found,
        even if rpmbuild is present.
        """
        mock_which.return_value = "/usr/bin/rpmbuild"
        self.assertFalse(self.installer.supports(self.ctx))


class RpmBuildTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(isolated_root(self, {}))
        self.repo = root / "demo"
        self.repo.mkdir()
        self.home = root / "home"
        self.packages = self.home / "rpmbuild" / "RPMS" / "noarch"
        self.packages.mkdir(parents=True)
        for name in (BUILT, "demo-0.9-1.noarch.rpm", "sibling-1.0-1.noarch.rpm"):
            earlier = self.packages / name
            earlier.touch()
            os.utime(earlier, (0, 0))

    def _install(self, spec: str, name: str) -> list[list[str]]:
        """
        Args:
            spec: the name of the repository's .spec file.
            name: the package name that file holds.

        Returns:
            The programs that were called; the build writes BUILT.
        """
        text = f"Name: {name}\nVersion: 1.0\n"
        (self.repo / spec).write_text(text, encoding="utf-8")
        build = f"echo built > '{self.packages / BUILT}'"
        calls = fake_programs(self, {"sudo": "", "dnf": "", "rpmbuild": build})
        self.out = io.StringIO()
        with redirect_stdout(self.out):
            RpmSpecInstaller().run(
                SimpleNamespace(repo_dir=str(self.repo), preview=False)
            )
        return calls()

    def test_only_the_packages_of_this_build_are_installed(self) -> None:
        self.assertEqual(
            self._install("demo.spec", "demo"),
            [
                ["sudo", "dnf", "builddep", "-y", "./demo.spec"],
                ["rpmbuild", "-ba", "./demo.spec"],
                ["sudo", "dnf", "install", "-y", str(self.packages / BUILT)],
            ],
        )

    def test_a_file_name_is_never_taken_for_a_command(self) -> None:
        spec = "a;:>injected;$(:>injected).spec"

        self.assertIn(["rpmbuild", "-ba", f"./{spec}"], self._install(spec, "demo"))
        self.assertFalse((self.repo / "injected").exists())

    def test_the_sources_are_packed_under_a_plain_name(self) -> None:
        self._install("demo.spec", "demo")

        packed = self.home / "rpmbuild" / "SOURCES" / "demo-1.0.tar.gz"
        self.assertTrue(packed.is_file())

    def test_a_package_name_with_a_path_replaces_no_other_folder(self) -> None:
        kept = self.home / "kept-1.0" / "notes"
        kept.parent.mkdir()
        kept.touch()

        self._install("demo.spec", "../../kept")

        self.assertTrue(kept.exists())

    def test_the_name_of_a_spec_file_does_not_steer_the_terminal(self) -> None:
        for name in ("", "../../kept"):
            with self.subTest(name=name):
                self._install("a\x1b[2J.spec", name)

                shown = self.out.getvalue()
                warning = next(
                    line for line in shown.splitlines() if line.startswith("[Warning]")
                )
                self.assertIn("a\\x1b[2J.spec'", warning)
                self.assertNotIn("\x1b", shown)


if __name__ == "__main__":
    unittest.main()
