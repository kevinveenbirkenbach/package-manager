from __future__ import annotations

from pathlib import Path
from typing import Any

from pkgmgr.actions.repository.configure.declaration import (
    DECLARATION_PATH,
    DeclarationError,
    load,
)
from pkgmgr.actions.repository.configure.merge import named_branches
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.queries import get_repo_root
from pkgmgr.core.text import visible

from .github_rules import refuse_closed_on_github


def _takes_no_push(protection: dict[str, Any]) -> bool:
    """
    Args:
        protection: the declared protection of a branch.

    Returns:
        Whether GitHub refuses a new commit that anybody pushes to the branch,
        also an admin: it wants a pull request and exempts nobody, or checks
        that such a commit cannot have yet.
    """
    if protection.get("enforce_admins") is not True:
        return False
    checks = protection.get("required_status_checks") or {}
    if checks.get("contexts") or checks.get("checks"):
        return True
    reviews = protection.get("required_pull_request_reviews")
    exempt = (reviews or {}).get("bypass_pull_request_allowances") or {}
    return reviews is not None and not any(exempt.values())


def _declaration(cwd: str) -> dict[str, Any]:
    """
    Args:
        cwd: any directory inside the repository.

    Returns:
        What the repository declares about itself, nothing when it has no
        declaration or one that cannot be read; that is printed.
    """
    root = get_repo_root(cwd=cwd)
    try:
        return (load(Path(root)) if root else None) or {}
    except DeclarationError as exc:
        print(f"[WARN] {visible(str(exc))}")
        return {}


def _default_branch(branch: str, cwd: str) -> str:
    """
    Args:
        branch: the main branch that a command is about to push.
        cwd: any directory inside the repository.

    Returns:
        The default branch of origin as the clone last saw it; the given one when
        it saw none, that branch is gone, or git names no branch.
    """
    try:
        head = run(
            ["rev-parse", "--symbolic-full-name", "refs/remotes/origin/HEAD"],
            cwd=cwd,
            scan=True,
        )
    except GitRunError:
        return branch
    name = head.removeprefix("refs/remotes/origin/")
    return branch if name in ("", "HEAD", head) else name


def refuse_closed_main(
    branch: str, way: str, cwd: str, remote: str = "", certain: bool = False
) -> None:
    """
    Args:
        branch: the main branch that a command is about to push.
        way: a sentence that names what works instead.
        cwd: any directory inside the repository.
        remote: where it goes, when GitHub is to be asked too.
        certain: as refuse_closed_on_github takes it.

    Raises:
        RuntimeError: the repository's own declaration closes the branch, or
            GitHub does, so the server would refuse it after everything else was
            done; or as refuse_closed_on_github raises it.
    """
    declared = _declaration(cwd)
    settings = declared.get("repository") or {}
    default = settings.get("default_branch") or _default_branch(branch, cwd)
    rules = named_branches(declared.get("branches", []), default)
    for item in rules:
        if item["name"] == branch and _takes_no_push(item.get("protection") or {}):
            raise RuntimeError(
                f"{branch} takes changes only through a pull request here, says "
                f"{DECLARATION_PATH}. {way}"
            )
    if remote:
        refuse_closed_on_github(branch, remote, way, cwd, certain)
