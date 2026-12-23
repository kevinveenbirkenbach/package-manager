from __future__ import annotations

import io
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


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
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with (
        patch("sys.stdin", io.StringIO(typed) if isinstance(typed, str) else typed),
        redirect_stdout(out),
        redirect_stderr(err),
    ):
        try:
            dispatch_command(create_parser("pkgmgr").parse_args(argv), ctx)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()
