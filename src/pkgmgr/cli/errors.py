from __future__ import annotations

import os
import sys
from typing import NoReturn

from pkgmgr.core.repository.selected import has_explicit_selection


def fail(message: str, code: int = 1) -> NoReturn:
    """
    Args:
        message: what failed, for which repository, and the next step.
        code: the exit code, 2 for a usage error, else 1.

    Raises:
        SystemExit: always, after the message went to stderr.
    """
    print(f"[ERROR] {message}", file=sys.stderr)
    sys.exit(code)


def selection_text(args) -> str:
    """
    Args:
        args: parsed CLI arguments.

    Returns:
        The selection that picked no repository: the identifiers, the
        explicit filters, or the current directory.
    """
    identifiers = getattr(args, "identifiers", [])
    if identifiers:
        return ", ".join(identifiers)
    if has_explicit_selection(args):
        return "the selection"
    return f"the current directory {os.getcwd()}"


def fail_without_selection(command: str, args) -> NoReturn:
    """
    Args:
        command: the command that got no repository, for the message.
        args: parsed CLI arguments, which name the empty selection.

    Raises:
        SystemExit: always, with code 1.
    """
    fail(
        f"{command}: {selection_text(args)} matches no configured repository; "
        "nothing was done. Pass an identifier or --all; `pkgmgr list --all` "
        "prints the identifiers and `pkgmgr config add` adds a repository."
    )
