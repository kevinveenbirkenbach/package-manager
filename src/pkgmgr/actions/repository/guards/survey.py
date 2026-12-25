from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from pkgmgr.actions.branch.sweep.holds.losses import (
    CLOSED,
    HISTORY,
    LARGE,
    MOUNT,
    SUBMODULES,
    UNREADABLE,
    Loss,
)
from pkgmgr.actions.branch.sweep.model import Worktree
from pkgmgr.actions.repository.guards.damage import missing
from pkgmgr.actions.repository.guards.unsaved import unsaved_by_checkout
from pkgmgr.core.git.run import strict_env
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier

Repository = dict[str, Any]
KEYS = ("provider", "account", "repository")
UNREAD = (UNREADABLE, CLOSED)
OF_SUBMODULES = (SUBMODULES, HISTORY)
NO_WORK = (*UNREAD, *OF_SUBMODULES, LARGE, MOUNT)
CLEAN = "clean"
UNSAVED = "unsaved"
NOT_READ = "unreadable"
ABSENT = "absent"
IN_SUBMODULES = "submodules"
IN_LARGE_FILES = "large-files"
IN_GONE_WORKTREES = "worktrees"


@dataclass(frozen=True)
class Place:
    """
    Args:
        directory: the folder of one checkout; None when the entry cannot tell.
        worktree: the branch of a linked worktree, or its folder without one;
            None for the folder that the config names.
        gone: a linked worktree whose folder does not exist.
        losses: what the check found there.
    """

    directory: str | None
    worktree: str | None
    gone: bool
    losses: list[Loss]

    @property
    def work(self) -> list[Loss]:
        return [loss for loss in self.losses if loss.kind not in NO_WORK]

    @property
    def unread(self) -> list[Loss]:
        return [loss for loss in self.losses if loss.kind in UNREAD]


@dataclass(frozen=True)
class Looked:
    """
    Args:
        identifier: provider/account/repository, without what the entry lacks;
            the directory when it lacks all three.
        name: the short name that the commands of pkgmgr take.
        directory: where the working copy is; None when the entry cannot tell.
        cloned: whether something is there.
        places: the checkouts looked into, none without a clone.
    """

    identifier: str
    name: str
    directory: str | None
    cloned: bool
    places: list[Place]

    @property
    def state(self) -> str:
        if any(place.unread for place in self.places):
            return NOT_READ
        if not self.cloned:
            return ABSENT
        return UNSAVED if any(place.work for place in self.places) else CLEAN

    @property
    def unchecked(self) -> list[str]:
        kinds = {loss.kind for place in self.places for loss in place.losses}
        found = {
            IN_SUBMODULES: not kinds.isdisjoint(OF_SUBMODULES),
            IN_LARGE_FILES: LARGE in kinds,
            IN_GONE_WORKTREES: any(place.gone for place in self.places),
        }
        return [what for what, there in found.items() if there]


def _place(directory: str, tree: Worktree | None, losses: list[Loss]) -> Place:
    if tree is None:
        return Place(directory, None, False, losses)
    name = tree.path if tree.branch is None else tree.branch
    gone = os.path.isabs(tree.path) and missing(tree.path)
    return Place(tree.path, name, gone, losses)


def _unresolved(identifier: str, lacking: list[str]) -> Looked:
    reason = f"its config entry has no {', no '.join(lacking)}"
    place = Place(None, None, False, [Loss(UNREADABLE, None, reason)])
    return Looked(identifier, identifier, None, False, [place])


def _identity(repo: Repository) -> tuple[str, list[str]]:
    lacking = [key for key in KEYS if not repo.get(key)]
    present = [str(repo[key]) for key in KEYS if key not in lacking]
    return "/".join(present), lacking


def _look(repo: Repository, base_dir: str, all_repos: list[Repository]) -> Looked:
    identifier, lacking = _identity(repo)
    if lacking and not repo.get("directory"):
        return _unresolved(identifier, lacking)
    directory = resolve_repo_dir(base_dir, repo)
    if not identifier:
        identifier = directory
    name = identifier if lacking else str(get_repo_identifier(repo, all_repos))
    found = unsaved_by_checkout(directory)
    places = [_place(directory, tree, losses) for tree, losses in found]
    return Looked(identifier, name, directory, bool(places), places)


def survey(
    selected: list[Repository], base_dir: str, all_repos: list[Repository]
) -> list[Looked]:
    """
    Args:
        selected: the entries of the config to look at.
        base_dir: base directory of repositories without a `directory` setting.
        all_repos: every configured repository.

    Returns:
        What each of them holds that is saved nowhere else, in their order.
        Only git is started, without the GIT_* variables of the caller, and
        nothing is written or fetched.
    """
    with strict_env():
        return [_look(repo, base_dir, all_repos) for repo in selected]
