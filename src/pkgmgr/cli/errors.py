from __future__ import annotations

import os
import subprocess
import sys
from typing import NoReturn

from pkgmgr.core.repository.selected import has_explicit_selection

USER_ERRORS = (
    RuntimeError,
    subprocess.CalledProcessError,
    EOFError,
    KeyboardInterrupt,
)
INTERRUPTED = 130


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


def _explain(error: BaseException) -> str:
    """
    Args:
        error: one of USER_ERRORS.

    Returns:
        What happened and the next step, without the command in front.
    """
    if isinstance(error, KeyboardInterrupt):
        return "interrupted. A step that had started may be half done."
    if isinstance(error, EOFError):
        return (
            "a question got no answer because the input is closed. Run the "
            "command in a terminal, or pipe the answers in."
        )
    if isinstance(error, subprocess.CalledProcessError):
        command = error.cmd if isinstance(error.cmd, str) else " ".join(error.cmd[:3])
        return (
            f"`{command}` ended with exit code {error.returncode}. Its "
            "output above says why."
        )
    return str(error)


def fail_for(context: str, error: BaseException) -> NoReturn:
    """
    Args:
        context: the command, and the repository when one is known, that
            was running when the error came up.
        error: one of USER_ERRORS: a refusal or failure the user can
            cause, which gets a message instead of a traceback.

    Raises:
        SystemExit: always; with code 130 after an interrupt, else 1.
    """
    code = INTERRUPTED if isinstance(error, KeyboardInterrupt) else 1
    fail(f"{context}: {_explain(error)}", code)
