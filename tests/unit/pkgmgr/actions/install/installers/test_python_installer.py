import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.install.context import RepoContext
from pkgmgr.actions.install.installers.python import PythonInstaller

RUN = "pkgmgr.actions.install.installers.python.run_command"


class TestPythonInstaller(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo_dir = Path(tmp.name)
        repo = {"repository": "tool"}
        self.ctx = RepoContext(
            repo=repo,
            identifier="tool",
            repo_dir=tmp.name,
            repositories_base_dir=tmp.name,
            bin_dir=tmp.name,
            all_repos=[repo],
            no_verification=False,
            preview=False,
            quiet=False,
            clone_mode="ssh",
            update_dependencies=False,
        )
        self.installer = PythonInstaller()

    def _pyproject(self, text: str) -> None:
        (self.repo_dir / "pyproject.toml").write_text(text)

    def test_a_repository_without_a_pyproject_is_not_supported(self) -> None:
        self.assertFalse(self.installer.supports(self.ctx))

    def test_a_pyproject_counts_when_it_names_a_package(self) -> None:
        for text, supported in (
            ("[project]\nname = 'tool'\n", True),
            ("[build-system]\nrequires = ['setuptools']\n", True),
            ("[tool.ruff]\nline-length = 88\n", False),
            ("[project-notes]\nname = 'tool'\n", False),
            ("[project]\nname = 'app'\n[tool.uv]\npackage = false\n", False),
            ("[project]\nname = 'app'\n[tool.poetry]\npackage-mode = false\n", False),
            ("[project]\nname = 'app'\n[tool.pdm]\ndistribution = false\n", False),
            ("[project]\nname = 'tool'\n[tool.uv]\npackage = true\n", True),
            ("[project]\nname = 'tool'\n[tool]\nuv = 'x'\n[[tool.pdm]]\n", True),
            ("[project\n", True),
        ):
            with self.subTest(text):
                self._pyproject(text)
                self.assertEqual(self.installer.supports(self.ctx), supported)

    def test_a_setup_file_beside_settings_of_tools_is_a_package(self) -> None:
        self._pyproject("[tool.ruff]\nline-length = 88\n")
        for name, content, supported in (
            ("setup.cfg", "[flake8]\nmax-line-length = 88\n", False),
            ("setup.cfg", "[metadata]\nname = tool\n", True),
            ("setup.py", "", True),
        ):
            with self.subTest(name, content=content):
                setup = self.repo_dir / name
                setup.write_text(content)
                self.assertEqual(self.installer.supports(self.ctx), supported)
                setup.unlink()

    def test_run_installs_the_repository_with_pip(self) -> None:
        self._pyproject("[project]\nname = 'tool'\n")
        with patch(RUN) as run_command:
            self.installer.run(self.ctx)

        self.assertEqual(run_command.call_args.args[0][-2:], ["install", "."])
        self.assertEqual(run_command.call_args.kwargs["cwd"], self.ctx.repo_dir)

    def test_the_configured_pip_may_have_arguments(self) -> None:
        self._pyproject("[project]\nname = 'tool'\n")
        with (
            patch(RUN) as run_command,
            patch.dict(os.environ, {"PKGMGR_PIP": "python3 -m pip"}),
        ):
            self.installer.run(self.ctx)

        self.assertEqual(
            run_command.call_args.args[0], ["python3", "-m", "pip", "install", "."]
        )


if __name__ == "__main__":
    unittest.main()
