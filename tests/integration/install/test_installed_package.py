from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
SMALLTOOL = Path(__file__).with_name("smalltool")
BUILT_FROM = ("pyproject.toml", "README.md", "LICENSE")
BYTECODE = shutil.ignore_patterns("__pycache__", "*.egg-info")
LENT = ["yaml", "jinja2", "markupsafe"] + ["tomli"] * (sys.version_info < (3, 11))


def _folders(modules: list[str]) -> set[str]:
    """
    Args:
        modules: the packages that pkgmgr imports.

    Returns:
        The folders that hold them for the Python that runs the tests.
    """
    found = [importlib.import_module(name).__file__ for name in modules]
    return {str(Path(source).resolve().parents[1]) for source in found if source}


class InstalledPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name).resolve()
        cls.home = cls.root / "home"
        cls.home.mkdir()
        source = cls.root / "source"
        shutil.copytree(ROOT / "src", source / "src", ignore=BYTECODE)
        for name in BUILT_FROM:
            shutil.copy2(ROOT / name, source)
        build = ["wheel", "--no-build-isolation", "--no-deps", "--wheel-dir"]
        cls._run(sys.executable, "-m", "pip", *build, cls.root, source)
        (cls.wheel,) = cls.root.glob("*.whl")
        cls.venv = cls.root / "venv"
        cls._run(sys.executable, "-m", "venv", cls.venv)
        python = cls.venv / "bin" / "python"
        cls._run(python, "-m", "pip", "install", "--no-deps", cls.wheel)
        (packages,) = cls.venv.glob("lib/python*/site-packages")
        (packages / "lent.pth").write_text("\n".join(_folders(LENT)), encoding="utf-8")

    @classmethod
    def _run(cls, *command: str | Path) -> str:
        """
        Args:
            command: a program with its arguments, which gets no address of a
                package index and nothing of the environment of the tests.

        Returns:
            What it printed on stdout.
        """
        done = subprocess.run(
            list(map(str, command)),
            cwd=cls.home,
            env={
                "HOME": str(cls.home),
                "PATH": os.environ["PATH"],
                "PIP_NO_INDEX": "1",
                "TMPDIR": str(cls.root),
            },
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode:
            raise AssertionError(f"{command}: {done.stdout}{done.stderr}")
        return done.stdout

    def _pkgmgr(self, *arguments: str) -> str:
        return self._run(self.venv / "bin" / "pkgmgr", *arguments)

    def test_the_command_of_the_package_names_its_version(self) -> None:
        self.assertIn(f"-{self._pkgmgr('--version').strip()}-", self.wheel.name)

    def test_a_project_is_installed_beside_pkgmgr(self) -> None:
        project = self.root / "smalltool"
        shutil.copytree(SMALLTOOL, project, ignore=BYTECODE)
        (project / "project.toml").rename(project / "pyproject.toml")
        entry = {"provider": "example.org", "account": "sam", "repository": "smalltool"}
        config = self.home / ".config" / "pkgmgr" / "config.yaml"
        config.parent.mkdir(parents=True)
        entries = [{**entry, "directory": str(project)}]
        config.write_text(yaml.safe_dump({"repositories": entries}), encoding="utf-8")

        self._pkgmgr("install", "example.org/sam/smalltool")

        command = self.home / ".local" / "bin" / "smalltool"
        self.assertEqual(self._run(command), "smalltool runs\n")
        self.assertEqual(list(self.venv.rglob("smalltool*")), [])


if __name__ == "__main__":
    unittest.main()
