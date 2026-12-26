import io
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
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

    def _commands(self, activated: str) -> list[list[str]]:
        """
        Args:
            activated: the virtual environment the user has activated, or "".

        Returns:
            What installs the repository, whose folder is the home directory.
        """
        self._pyproject("[project]\nname = 'tool'\n")
        environment = {"PKGMGR_PIP": "", "VIRTUAL_ENV": activated}
        with (
            patch(RUN) as run_command,
            patch.dict(os.environ, {**environment, "HOME": self.ctx.repo_dir}),
        ):
            self.installer.run(self.ctx)
        return [call.args[0] for call in run_command.call_args_list]

    def test_an_activated_environment_is_used(self) -> None:
        activated = self.repo_dir / "activated"

        self.assertEqual(
            self._commands(str(activated)),
            [[str(activated / "bin/python"), "-m", "pip", "install", "."]],
        )

    def test_the_environment_of_pkgmgr_stays_clean(self) -> None:
        link = self.repo_dir / "link"
        link.symlink_to(sys.prefix)
        own = self.repo_dir / ".venvs/tool"
        for activated in ("", sys.prefix, str(link)):
            with self.subTest(activated=activated):
                create, install = self._commands(activated)

                self.assertEqual(create[-1], str(own))
                self.assertEqual(install, [str(own / "bin/pip"), "install", "."])

    def test_no_file_of_the_current_folder_runs_for_a_new_environment(self) -> None:
        ran = self.repo_dir / "ran"
        (self.repo_dir / "venv.py").write_text(f"open({str(ran)!r}, 'w')\n")
        create = self._commands("")[0][:-1]

        shown = subprocess.run(
            [*create, "--help"], cwd=self.repo_dir, check=True, capture_output=True
        )

        self.assertIn(b"ENV_DIR", shown.stdout)
        self.assertFalse(ran.exists())

    def test_the_configured_pip_goes_first_and_may_have_arguments(self) -> None:
        self._pyproject("[project]\nname = 'tool'\n")
        environment = {"PKGMGR_PIP": "python3 -m pip", "VIRTUAL_ENV": "/activated"}
        with patch(RUN) as run_command, patch.dict(os.environ, environment):
            self.installer.run(self.ctx)

        self.assertEqual(
            run_command.call_args.args[0], ["python3", "-m", "pip", "install", "."]
        )

    def _failing(self, said: str) -> list[str]:
        """
        Args:
            said: what pip prints on stderr before it ends with exit code 3.

        Returns:
            The lines on stderr, those of pip included.
        """
        self._pyproject("[project]\nname = 'tool'\n")
        pip = shlex.quote(str(Path(__file__).with_name("failing_pip")))
        err = io.StringIO()
        with (
            patch.dict(os.environ, {"PKGMGR_PIP": pip, "PIP_SAYS": said}),
            redirect_stdout(io.StringIO()),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as stopped,
        ):
            self.installer.run(self.ctx)
        self.assertEqual(stopped.exception.code, 3)
        return err.getvalue().splitlines()

    def test_folders_setuptools_cannot_tell_apart_end_in_one_clear_line(self) -> None:
        for kind, setting in (
            ("packages", "[tool.setuptools.packages.find]"),
            ("modules", "[tool.setuptools]"),
        ):
            with self.subTest(kind):
                pip = (
                    f"error: Multiple top-level {kind} discovered in a flat-layout: "
                    "['web', 'data']."
                )

                *_, last = self._failing(pip)

                self.assertIn("data, web", last)
                self.assertIn("pyproject.toml", last)
                self.assertIn(f"the table {setting} with the line", last)

    def test_any_other_failure_of_pip_is_shown_once_more_at_the_end(self) -> None:
        lines = self._failing("ERROR: No matching distribution found")

        self.assertEqual(lines.count("ERROR: No matching distribution found"), 2)
        self.assertNotIn("pyproject.toml", "".join(lines))


if __name__ == "__main__":
    unittest.main()
