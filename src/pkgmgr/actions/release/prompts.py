from __future__ import annotations

import sys

from pkgmgr.core.prompt import confirmed


def closing_question(branch: str) -> str:
    return (
        f"Merge branch {branch!r} into the main branch and delete it here and on "
        "origin?"
    )


def may_close_branch(branch: str, force: bool) -> bool:
    """
    Args:
        branch: the branch that was released.
        force: whether --force already said yes.

    Returns:
        Whether the user wants it closed; never without a terminal, where nobody
        can answer.
    """
    return force or (sys.stdin.isatty() and confirmed(closing_question(branch)))


def confirm_proceed_release() -> bool:
    """
    Ask whether to proceed with the REAL release after the preview phase.
    """
    try:
        return confirmed("Proceed with the actual release?")
    except KeyboardInterrupt:
        return False
