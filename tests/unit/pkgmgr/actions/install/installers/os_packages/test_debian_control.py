import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.install.context import RepoContext
from pkgmgr.actions.install.installers.os_packages.debian_control import (
    DebianControlInstaller,
)
from tests.support.git_sandbox import isolated_root
from tests.support.programs import fake_programs


class TestDebianControlInstaller(unittest.TestCase):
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
        self.installer = DebianControlInstaller()

    @patch("os.path.exists", return_value=True)
    @patch("shutil.which", return_value="/usr/bin/dpkg-buildpackage")
    def test_supports_true(self, mock_which, mock_exists):
        """
        supports() should return True when dpkg-buildpackage is available
        and a debian/control file exists in the repository.
        """
        self.assertTrue(self.installer.supports(self.ctx))

    @patch("os.path.exists", return_value=True)
    @patch("shutil.which", return_value=None)
    def test_supports_false_without_dpkg_buildpackage(self, mock_which, mock_exists):
        """
        supports() should return False when dpkg-buildpackage is not available,
        even if a debian/control file exists.
        """
        self.assertFalse(self.installer.supports(self.ctx))


class DebianBuildTests(unittest.TestCase):
    def test_a_file_name_is_never_taken_for_a_command_or_an_option(self) -> None:
        root = Path(isolated_root(self, {}))
        control = root / "demo" / "debian" / "control"
        control.parent.mkdir(parents=True)
        control.touch()
        for name in ("-demo_1.0_all.deb", "a;:>injected;.deb"):
            (root / name).touch()
        calls = fake_programs(
            self, dict.fromkeys(("sudo", "apt-get", "dpkg-buildpackage"), "")
        )

        with redirect_stdout(io.StringIO()):
            DebianControlInstaller().run(
                SimpleNamespace(repo_dir=str(root / "demo"), preview=False)
            )

        self.assertEqual(
            calls(),
            [
                ["sudo", "apt-get", "update"],
                ["sudo", "apt-get", "build-dep", "-y", "./"],
                ["dpkg-buildpackage", "-b", "-us", "-uc"],
                ["sudo", "dpkg", "-i", "./-demo_1.0_all.deb", "./a;:>injected;.deb"],
            ],
        )
        self.assertFalse((root / "injected").exists())


if __name__ == "__main__":
    unittest.main()
