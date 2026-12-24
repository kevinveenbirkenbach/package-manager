import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from pkgmgr.actions.install.context import RepoContext
from pkgmgr.actions.install.installers.makefile import MakefileInstaller
from pkgmgr.actions.install.installers.python import PythonInstaller
from pkgmgr.actions.install.pipeline import (
    CommandResolver,
    CommandState,
    InstallationPipeline,
)

MAKEFILE_RUN = "pkgmgr.actions.install.installers.makefile.run_command"
PYTHON_RUN = "pkgmgr.actions.install.installers.python.run_command"
PACKAGE = "[project]\nname = 'tool'\n"
NO_COMMAND = CommandState(command=None, layer=None)


def _add_program(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "tool").touch(0o755)


def _imitate_pip(command: list[str], **_options: object) -> None:
    if command[-2:] == ["install", "."]:
        _add_program(Path(command[0]).parent)


class TestMakefileInstaller(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name, "home")
        self.link = self.home / ".local/bin/tool"
        self.path = [self.link.parent]
        self.program = self.home / ".venvs/tool/bin/tool"
        self.repo_dir = Path(tmp.name, "tool")
        self.repo_dir.mkdir()
        repo = {
            "provider": "github.com",
            "account": "acme",
            "repository": "tool",
            "directory": str(self.repo_dir),
        }
        self.ctx = RepoContext(
            repo=repo,
            identifier="tool",
            repo_dir=str(self.repo_dir),
            repositories_base_dir=tmp.name,
            bin_dir=str(self.home / ".local/bin"),
            all_repos=[repo],
            no_verification=False,
            preview=False,
            quiet=False,
            clone_mode="ssh",
            update_dependencies=False,
        )
        self.installer = MakefileInstaller()

    def _makefile(self, text: str) -> None:
        (self.repo_dir / "Makefile").write_text(text)

    def test_a_repository_without_a_makefile_is_not_supported(self) -> None:
        self.assertFalse(self.installer.supports(self.ctx))

    def test_only_a_target_named_install_counts(self) -> None:
        for text, supported in (
            ("install:\n\t@true\n", True),
            ("install : build\n", True),
            ("all:\n\t@true\n", False),
            ("install-python:\n\t@true\n", False),
        ):
            with self.subTest(text):
                self._makefile(text)
                self.assertEqual(self.installer.supports(self.ctx), supported)

    def test_run_calls_make_install_in_the_repository(self) -> None:
        self._makefile("install:\n\t@true\n")
        with patch(MAKEFILE_RUN) as run_command:
            self.installer.run(self.ctx)
        run_command.assert_called_once_with(
            ["make", "install"], cwd=self.ctx.repo_dir, preview=False
        )

    def _install(self, make: object = None, in_venv: bool = False) -> MagicMock:
        """
        One call of pkgmgr, which reads the config anew.

        Args:
            make: what the call of make does.
            in_venv: whether pkgmgr runs in a virtual environment.

        Returns:
            What stood for the call of make.
        """
        (self.repo_dir / "pyproject.toml").write_text(PACKAGE)
        if self.ctx.repo.get("command"):
            del self.ctx.repo["command"]
        environment = {
            "HOME": str(self.home),
            "PATH": os.pathsep.join(map(str, self.path)),
            "PKGMGR_PIP": "",
        }
        with (
            patch.dict(os.environ, environment),
            patch.object(PythonInstaller, "_in_virtualenv", return_value=in_venv),
            patch.object(sys, "executable", str(self.home / "pkgmgr/bin/python")),
            patch(MAKEFILE_RUN, side_effect=make) as make_run,
            patch(PYTHON_RUN, side_effect=_imitate_pip),
        ):
            InstallationPipeline([self.installer, PythonInstaller()]).run(self.ctx)
        return make_run

    def test_a_makefile_without_install_leaves_the_package_to_pip(self) -> None:
        self._makefile("test:\n\t@true\n")

        self._install().assert_not_called()

        self.assertEqual(self.link.readlink(), self.program)

    def test_a_program_of_the_system_is_not_hidden_by_a_link(self) -> None:
        system = self.home / "system"
        _add_program(system)
        self.path = [system]
        with patch.object(CommandResolver, "resolve", return_value=NO_COMMAND):
            self._install()

        self.assertTrue(self.program.exists())
        self.assertFalse(self.link.is_symlink())

    def test_a_file_of_the_user_beside_the_path_is_not_replaced(self) -> None:
        _add_program(self.link.parent)
        self.path = [self.home / "empty"]

        self._install()

        self.assertTrue(self.program.exists())
        self.assertFalse(self.link.is_symlink())

    def test_the_environment_of_pkgmgr_gets_no_link(self) -> None:
        self._install(in_venv=True)

        self.assertTrue((self.home / "pkgmgr/bin/tool").exists())
        self.assertFalse(self.link.is_symlink())

    def test_the_link_to_what_pip_installed_does_not_hold_make_back(self) -> None:
        self._makefile("install:\n\t@true\n")
        for update in (False, False, True):
            self.ctx.force_update = update
            with self.subTest(update=update):
                self._install(make=SystemExit(2)).assert_called_once()
                self.assertEqual(self.link.readlink(), self.program)

    def test_what_make_installs_later_replaces_the_link(self) -> None:
        self._makefile("install:\n\t@true\n")
        self._install(make=SystemExit(2))
        other = self.home / "other"
        self.path.append(other)

        self._install(make=lambda *_, **__: _add_program(other))

        self.assertEqual(self.link.readlink(), other / "tool")

    def test_a_make_that_writes_through_the_link_keeps_the_command(self) -> None:
        self._makefile("install:\n\t@true\n")
        self._install(make=SystemExit(2))

        self._install(make=lambda *_, **__: self.link.write_text("new"))

        self.assertEqual(self.link.read_text(), "new")

    def test_the_link_comes_back_beside_a_file_of_the_user(self) -> None:
        self._makefile("install:\n\t@true\n")
        self._install(make=SystemExit(2))
        self.ctx.repo["alias"] = "other"
        file = self.link.with_name("other")
        file.write_text("mine")

        self._install()

        self.assertEqual(self.link.readlink(), self.program)
        self.assertFalse(file.is_symlink())
        self.assertEqual(file.read_text(), "mine")

    def test_no_link_is_made_for_a_repository_without_a_command(self) -> None:
        self._makefile("install:\n\t@true\n")
        self._install(make=SystemExit(2))
        self.ctx.repo.update(alias="other", command=None)

        self._install()

        self.assertIsNone(self.ctx.repo["command"])
        self.assertFalse(self.link.with_name("other").is_symlink())

    def test_a_preview_keeps_the_link(self) -> None:
        self._makefile("install:\n\t@true\n")
        self._install(make=SystemExit(2))
        self.ctx.preview = True

        self._install()

        self.assertEqual(self.link.readlink(), self.program)


if __name__ == "__main__":
    unittest.main()
