from __future__ import annotations

import io
import os
import unittest
import warnings
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pkgmgr import cli
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser
from tests.support.git_sandbox import isolated_root


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def repositories_of(account: str, *names: str) -> list[dict[str, Any]]:
    """
    Args:
        account: the owner on github.com.
        names: the repositories of this owner.

    Returns:
        One config entry per name.
    """
    return [
        {"provider": "github.com", "account": account, "repository": name}
        for name in names
    ]


def context_of(
    repos: list[dict[str, Any]], base: str | Path, home: str | Path
) -> CLIContext:
    """
    Args:
        repos: the configured repositories.
        base: the directory their checkouts live below.
        home: the directory of the config file and of the folder for commands.

    Returns:
        The configuration that names these repositories and nothing else.
    """
    return CLIContext(
        config_merged={"repositories": repos},
        repositories_base_dir=str(base),
        all_repositories=repos,
        binaries_dir=os.path.join(home, "bin"),
        user_config_path=os.path.join(home, "config.yaml"),
    )


def _captured(
    command: Callable[[], None], typed: str | Terminal
) -> tuple[int, str, str]:
    """
    Args:
        command: runs pkgmgr in this process.
        typed: as run_cli takes it.

    Returns:
        The exit code, standard output with the prompts, and standard error.
    """
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with (
        patch("sys.stdin", io.StringIO(typed) if isinstance(typed, str) else typed),
        redirect_stdout(out),
        redirect_stderr(err),
        warnings.catch_warnings(),
    ):
        warnings.simplefilter("ignore", ResourceWarning)
        try:
            command()
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def run_cli(
    argv: list[str], ctx: CLIContext, typed: str | Terminal = ""
) -> tuple[int, str, str]:
    """
    Args:
        argv: the command line after `pkgmgr`.
        ctx: the configuration the command sees.
        typed: what the user types at the prompts, in a Terminal when the
            command shall see one; a prompt beyond it raises EOFError.

    Returns:
        The exit code, standard output with the prompts, and standard error.
    """
    return _captured(
        lambda: dispatch_command(create_parser("pkgmgr").parse_args(argv), ctx), typed
    )


def run_main(
    argv: list[str], user_config: Path, typed: str = ""
) -> tuple[int, str, str]:
    """
    Args:
        argv: the command line after `pkgmgr`.
        user_config: the user config, read and written as by the program itself,
            with the files next to it as the default files.
        typed: what the user types at the prompts.

    Returns:
        The exit code, standard output and standard error.
    """
    with (
        patch.object(cli, "USER_CONFIG_PATH", str(user_config)),
        patch("sys.argv", ["pkgmgr", *argv]),
    ):
        return _captured(cli.main, typed)


class CheckoutCase(unittest.TestCase):
    """
    Attributes:
        root: a directory of its own, also the current directory.
        checkout: the empty checkout of the only repository, `alice/demo`.
    """

    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.checkout = os.path.join(self.root, "github.com", "alice", "demo")
        os.makedirs(self.checkout)

    def _run(self, *argv: str) -> tuple[int, str, str]:
        repositories = repositories_of("alice", "demo")
        return run_cli([*argv], context_of(repositories, self.root, self.root))
