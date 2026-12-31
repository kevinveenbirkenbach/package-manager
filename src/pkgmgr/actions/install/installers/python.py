from __future__ import annotations

import os
import re
import shlex
import shutil
import sys
import tomllib
from configparser import Error, RawConfigParser
from pathlib import Path

from pkgmgr.actions.install.context import RepoContext
from pkgmgr.actions.install.installers.base import BaseInstaller
from pkgmgr.core.command.ink import own_venv
from pkgmgr.core.command.resolve import command_names
from pkgmgr.core.command.run import CommandFailedError, run_command

FLAT_LAYOUT = re.compile(
    r"Multiple top-level (packages|modules) discovered in a flat-layout: \[(.*)\]"
)
REMEDIES = {
    "packages": (
        "folders",
        '[tool.setuptools.packages.find] with the line include = ["NAME*"]',
    ),
    "modules": (
        "Python files",
        '[tool.setuptools] with the line py-modules = ["NAME"]',
    ),
}

INTO_ONE_FOLDER = ("target", "prefix", "python")


def _unclear_layout(identifier: str, output: str) -> str | None:
    """
    Args:
        identifier: the repository pip could not install.
        output: what pip printed.

    Returns:
        What its owner has to add when setuptools found several packages and
        no setting that names the right ones; None after any other failure.
    """
    found = FLAT_LAYOUT.search(output)
    if found is None:
        return None
    kind, remedy = REMEDIES[found[1]]
    names = ", ".join(sorted(re.findall(r"'([^']+)'", found[2])))
    return (
        f"[ERROR] {identifier} does not say which of the {kind} {names} belong to its "
        "package. The owner of the project can add to pyproject.toml the table "
        f"{remedy}, where NAME is the right one of them."
    )


def _table(data: dict, name: str) -> dict:
    value = data.get(name)
    return value if isinstance(value, dict) else {}


def _fills_one_folder() -> bool:
    """
    Returns:
        Whether a variable or a settings file of pip leads every installation into
        one folder, whatever environment its pip belongs to. A file with errors
        counts, because it does not show where they go.
    """
    if any(os.environ.get(f"PIP_{name.upper()}") for name in INTO_ONE_FOLDER):
        return True
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    settings = RawConfigParser()
    try:
        settings.read(
            [
                "/etc/xdg/pip/pip.conf",
                "/etc/pip.conf",
                os.path.expanduser("~/.pip/pip.conf"),
                os.path.join(config, "pip", "pip.conf"),
                os.environ.get("PIP_CONFIG_FILE", ""),
            ],
            encoding="utf-8",
        )
    except (Error, UnicodeDecodeError):
        return True
    return any(
        value and name.removeprefix("--") in INTO_ONE_FOLDER
        for section in settings.sections()
        for name, value in settings.items(section)
    )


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

    def _pip_cmd(self, ctx: RepoContext) -> list[str]:
        """
        Args:
            ctx: the repository to install.

        Returns:
            The pip of PKGMGR_PIP, else that of the virtual environment the user
            has activated, unless pkgmgr runs from it, else that of the
            repository's own one.
        """
        chosen = self._users_pip()
        if chosen:
            return chosen
        return [os.path.join(own_venv(ctx.identifier), "bin", "pip")]

    @staticmethod
    def _users_pip() -> list[str]:
        """
        Returns:
            The pip that the user has chosen for every repository, as _pip_cmd
            names them, [] without one.
        """
        explicit = shlex.split(os.environ.get("PKGMGR_PIP", ""))
        if explicit:
            return explicit

        activated = os.environ.get("VIRTUAL_ENV")
        if activated and os.path.realpath(activated) != os.path.realpath(sys.prefix):
            return [os.path.join(activated, "bin", "python"), "-m", "pip"]
        return []

    def is_shared(self, _ctx: RepoContext) -> bool:
        return bool(self._users_pip()) or _fills_one_folder()

    def run(self, ctx: RepoContext) -> None:
        if not self.supports(ctx):
            return

        print(f"[python-installer] Installing Python project for {ctx.identifier}...")

        pip_cmd = self._pip_cmd(ctx)
        venv_dir = own_venv(ctx.identifier)
        if pip_cmd[0].startswith(venv_dir + os.sep) and not os.path.exists(venv_dir):
            create = [sys.executable, "-I", "-m", "venv", venv_dir]
            run_command(create, preview=ctx.preview)
        self._pip_install(ctx, pip_cmd)

        if ctx.force_update:
            print(f"[python-installer] repo '{ctx.identifier}' successfully upgraded.")

        print(f"[python-installer] Installation finished for {ctx.identifier}.")

    def _pip_install(self, ctx: RepoContext, pip_cmd: list[str]) -> None:
        """
        Args:
            ctx: the repository to install.
            pip_cmd: the pip that installs it.

        Raises:
            CommandFailedError: pip failed. When it could not tell the folders
                of the project apart, stderr says what its owner has to add.
        """
        command = [*pip_cmd, "install", "."]
        try:
            run_command(command, cwd=ctx.repo_dir, preview=ctx.preview)
        except CommandFailedError as failed:
            unclear = _unclear_layout(ctx.identifier, failed.output)
            if unclear:
                print(unclear, file=sys.stderr)
            raise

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
