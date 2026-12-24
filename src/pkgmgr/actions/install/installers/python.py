# src/pkgmgr/actions/install/installers/python.py
from __future__ import annotations

import os
import re
import shlex
import shutil
import sys
from pathlib import Path

from pkgmgr.actions.install.context import RepoContext
from pkgmgr.actions.install.installers.base import BaseInstaller
from pkgmgr.core.command.ink import own_venv
from pkgmgr.core.command.resolve import command_names
from pkgmgr.core.command.run import run_command

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


def _table(data: dict, name: str) -> dict:
    value = data.get(name)
    return value if isinstance(value, dict) else {}


class PythonInstaller(BaseInstaller):
    layer = "python"

    def supports(self, ctx: RepoContext) -> bool:
        if os.environ.get("PKGMGR_DISABLE_PYTHON_INSTALLER") == "1":
            print(
                "[INFO] PythonInstaller disabled via PKGMGR_DISABLE_PYTHON_INSTALLER."
            )
            return False

        return self._is_package(Path(ctx.repo_dir))

    def _is_package(self, repo_dir: Path) -> bool:
        """
        Args:
            repo_dir: the checkout.

        Returns:
            Whether its pyproject.toml names a package. One that uv, Poetry or
            PDM shall not build is none, and neither is one with settings of
            tools alone, unless a setup file beside it names the package. One
            that is not TOML counts, so that pip reports it.
        """
        try:
            text = (repo_dir / "pyproject.toml").read_text("utf-8", errors="ignore")
            data = tomllib.loads(text)
        except OSError:
            return False
        except tomllib.TOMLDecodeError:
            return True
        tools = _table(data, "tool")
        switches = (
            _table(tools, "uv").get("package"),
            _table(tools, "poetry").get("package-mode"),
            _table(tools, "pdm").get("distribution"),
        )
        if False in switches:
            return False
        return bool({"project", "build-system"} & data.keys()) or self._has_setup(
            repo_dir
        )

    def _has_setup(self, repo_dir: Path) -> bool:
        if (repo_dir / "setup.py").is_file():
            return True
        try:
            text = (repo_dir / "setup.cfg").read_text("utf-8", errors="ignore")
        except OSError:
            return False
        return bool(re.search(r"^\[metadata\]", text, re.MULTILINE))

    def _in_virtualenv(self) -> bool:
        if os.environ.get("VIRTUAL_ENV"):
            return True
        base = getattr(sys, "base_prefix", sys.prefix)
        return sys.prefix != base

    def _pip_cmd(self, ctx: RepoContext) -> list[str]:
        """
        Args:
            ctx: the repository to install.

        Returns:
            The pip of PKGMGR_PIP, else that of the virtual environment pkgmgr
            runs in, else that of the repository's own one.
        """
        explicit = shlex.split(os.environ.get("PKGMGR_PIP", ""))
        if explicit:
            return explicit

        if self._in_virtualenv():
            return [sys.executable, "-m", "pip"]

        return [os.path.join(own_venv(ctx.identifier), "bin", "pip")]

    def run(self, ctx: RepoContext) -> None:
        if not self.supports(ctx):
            return

        print(f"[python-installer] Installing Python project for {ctx.identifier}...")

        pip_cmd = self._pip_cmd(ctx)
        venv_dir = own_venv(ctx.identifier)
        if pip_cmd[0].startswith(venv_dir + os.sep) and not os.path.exists(venv_dir):
            run_command([sys.executable, "-m", "venv", venv_dir], preview=ctx.preview)
        run_command([*pip_cmd, "install", "."], cwd=ctx.repo_dir, preview=ctx.preview)

        if ctx.force_update:
            # test-visible marker
            print(f"[python-installer] repo '{ctx.identifier}' successfully upgraded.")

        print(f"[python-installer] Installation finished for {ctx.identifier}.")

    def program(self, ctx: RepoContext) -> str | None:
        """
        Args:
            ctx: the repository that run() has just installed.

        Returns:
            Its program in its own virtual environment. None when pip filled
            another one, when the config declares the command, or when the PATH
            or the folder of the links has a program of that name, which a link
            would hide or replace.
        """
        folder = os.path.join(own_venv(ctx.identifier), "bin")
        if "command" in ctx.repo or os.path.dirname(self._pip_cmd(ctx)[0]) != folder:
            return None
        names = command_names(ctx.repo, ctx.identifier, ctx.repo_dir)
        places = (os.path.join(ctx.bin_dir, name) for name in names)
        if any(map(shutil.which, names)) or any(map(os.path.exists, places)):
            return None
        found = (shutil.which(name, path=folder) for name in names)
        return next(filter(None, found), None)
