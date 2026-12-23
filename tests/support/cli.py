from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser


def run_cli(argv: list[str], ctx: CLIContext, typed: str = "") -> tuple[int, str, str]:
    """
    Args:
        argv: the command line after `pkgmgr`.
        ctx: the configuration the command sees.
        typed: what the user types at the prompts; a prompt beyond it raises
            EOFError.

    Returns:
        The exit code, standard output with the prompts, and standard error.
    """
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with (
        patch("sys.stdin", io.StringIO(typed)),
        redirect_stdout(out),
        redirect_stderr(err),
    ):
        try:
            dispatch_command(create_parser("pkgmgr").parse_args(argv), ctx)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()
