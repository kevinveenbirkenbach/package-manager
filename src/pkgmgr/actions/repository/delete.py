from __future__ import annotations

import os
import sys

from pkgmgr.actions.branch.nofollow import remove_tree
from pkgmgr.actions.branch.sweep.holds.losses import (
    CHANGED,
    CLOSED,
    COMMITS,
    IGNORED,
    NEW,
    SUBMODULES,
    WORKTREES,
    Loss,
)
from pkgmgr.actions.gc.risk.sources.store_items import _objects, borrowers
from pkgmgr.actions.repository.guards.unsaved import first_names, unsaved_work
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.text import visible

HEADINGS = {
    "changed or untracked files": (CHANGED, NEW),
    "commits or git notes that are on no remote, in": (COMMITS,),
    "other checkouts that need its git history": (WORKTREES,),
    "ignored files that nothing brings back": (IGNORED, CLOSED),
    "submodules, whose own work is not checked": (SUBMODULES,),
}


def _reasons(losses: list[Loss]) -> list[str]:
    """
    Args:
        losses: what the working copy holds.

    Returns:
        One phrase per kind of work.
    """
    named = {
        heading: [loss.text for loss in losses if loss.kind in kinds]
        for heading, kinds in HEADINGS.items()
    }
    headed = set().union(*HEADINGS.values())
    return [
        *(f"{heading}: {first_names(t)}" for heading, t in named.items() if t),
        *(loss.text for loss in losses if loss.kind not in headed),
    ]


def _borrowed(repo_dir: str, known: list[str]) -> list[str]:
    """
    Args:
        repo_dir: the working copy that is about to be deleted.
        known: the folders of all configured repositories.

    Returns:
        A phrase that names those of them, and of the clones in them, that read
        its git objects and break without it.
    """
    try:
        found = borrowers(known).get(_objects(repo_dir), [])
    except (OSError, UnicodeError) as exc:
        return [f"nobody can tell who borrows its git objects: {visible(str(exc))}"]
    names = first_names([visible(path) for path in found])
    return [f"repositories that borrow its git objects: {names}"] if found else []


def _may_go(identifier: str, repo_dir: str, known: list[str]) -> bool:
    reasons = [*_reasons(unsaved_work(repo_dir)), *_borrowed(repo_dir, known)]
    if reasons:
        listed = "".join(f"\n  - {reason}" for reason in reasons)
        print(
            f"Refusing to delete '{repo_dir}' of {identifier}. It may hold work that "
            f"exists nowhere else:{listed}\n"
            "Save what you need elsewhere, or remove the directory by hand.",
            file=sys.stderr,
        )
    return not reasons


def _remove(identifier: str, repo_dir: str) -> bool:
    try:
        remove_tree(repo_dir)
    except OSError as exc:
        print(
            f"Error: '{repo_dir}' of {identifier} was not deleted completely: {exc}\n"
            "Check what is left of it and remove that by hand.",
            file=sys.stderr,
        )
        return False
    print(f"Deleted repository directory '{repo_dir}' for {identifier}.")
    return True


def _delete(identifier: str, repo_dir: str, known: list[str], preview: bool) -> bool:
    if not os.path.lexists(repo_dir):
        print(f"Repository directory '{repo_dir}' not found for {identifier}.")
        return True
    if not _may_go(identifier, repo_dir, known):
        return False
    question = (
        f"Delete the whole working copy '{repo_dir}' of {identifier}, with its git "
        "history and all files that git ignores?"
    )
    if not confirmed(question):
        print(f"Skipped deletion of '{repo_dir}' for {identifier}.")
        return False
    if preview:
        print(f"[Preview] Would delete directory '{repo_dir}' for {identifier}.")
        return True
    return _may_go(identifier, repo_dir, known) and _remove(identifier, repo_dir)


def _list(targets: list[tuple[str, str]], known: list[str]) -> None:
    found = [target for target in targets if os.path.lexists(target[1])]
    going = [
        f"  - {name}: {path}" for name, path in found if _may_go(name, path, known)
    ]
    print("[pkgmgr] Working copies that would be deleted:")
    print("\n".join(going) if going else "  none")


def _folder(base: str, repo: dict) -> str:
    """
    Args:
        base: base directory of repositories without a `directory` setting.
        repo: a configured repository.

    Returns:
        Its folder, without a symbolic link on the way to it. The folder itself
        may be one, which is refused later.
    """
    parent, name = os.path.split(os.path.abspath(resolve_repo_dir(base, repo)))
    return os.path.join(os.path.realpath(parent), name)


def delete_repos(
    selected_repos,
    repositories_base_dir,
    all_repos,
    preview: bool = False,
    list_only: bool = False,
) -> None:
    """
    Args:
        selected_repos: the repositories whose working copies are deleted, each
            after one question; one that may hold unsaved work is refused.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        all_repos: every configured repository.
        preview: ask as usual, but only print what would be deleted.
        list_only: print what would be deleted and what would be refused,
            without asking or deleting.

    Raises:
        SystemExit: code 1 after every repository was attempted, when one was
            refused, declined or could not be deleted. A mere list never fails
            so.
    """
    targets = [
        (
            get_repo_identifier(repo, all_repos),
            _folder(repositories_base_dir, repo),
        )
        for repo in selected_repos
    ]
    known = [_folder(repositories_base_dir, repo) for repo in all_repos]
    if list_only:
        _list(targets, known)
        return
    done = [_delete(name, path, known, preview) for name, path in targets]
    if not all(done):
        sys.exit(1)
