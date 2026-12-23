from __future__ import annotations

import os
import re

from ..model import COMPOSE_DOWN, HOST_PRUNE, STOPPED, VOLUMES, Candidate
from ..probes import _inside


def _compose(c: Candidate) -> None:
    if c.tree and c.repo.containers:
        mine = [x for x in c.repo.containers if _inside(x.working_dir, c.tree.path)]
        c.item.compose_projects = sorted({x.project for x in mine})
        c.item.images = sorted({x.image for x in mine})


def _default_project(folder: str) -> str:
    """
    Args:
        folder: the directory a compose stack is started in.

    Returns:
        The project name Docker Compose gives that stack by default.
    """
    return re.sub("[^a-z0-9_-]", "", os.path.basename(folder).lower()).lstrip("_-")


def _sole_owner(c: Candidate, project: str) -> bool:
    """
    Args:
        c: a candidate with a worktree.
        project: a compose project that has containers in it.

    Returns:
        Whether no other checkout of the repository can have volumes of that
        project. Docker finds them by the project name alone, and a checkout
        whose stack is down has no container that shows the name.
    """
    root = c.tree.path
    started_in = {x.working_dir for x in c.repo.containers if x.project == project}
    others = {c.repo.repo, *map(os.path.dirname, c.snapshot[4][1])} - {root}
    return (
        started_in == {root}
        and _default_project(root) == project
        and project not in map(_default_project, others)
    )


def _stack_part(c: Candidate) -> list[str]:
    """
    Args:
        c: the classified candidate.

    Returns:
        The actions that remove its compose stacks. Volumes go only with a
        merged branch, or under scope `purge`, which asks for each item, and
        only when no other checkout can own them.
    """
    finished = c.item.merged or c.repo.scope == "purge"
    part: list[str] = []
    for project in c.item.compose_projects:
        part.append(f"{COMPOSE_DOWN}{project}")
        if finished and _sole_owner(c, project):
            part.append(f"{VOLUMES}{project}")
        part.append(f"images:{project}")
    return [*part, HOST_PRUNE] if part else []


def _shared_skip(c: Candidate) -> str | None:
    shared = sorted(
        {
            x.project
            for x in c.repo.containers
            if x.project in c.item.compose_projects
            and not _inside(x.working_dir, c.tree.path)
        }
    )
    if not shared:
        return None
    return (
        f"compose project {', '.join(shared)} also has containers outside the worktree"
    )


def _running_skip(c: Candidate) -> str | None:
    running = sorted(
        {
            x.project
            for x in c.repo.containers
            if x.project in c.item.compose_projects and x.state not in STOPPED
        }
    )
    if not running:
        return None
    return f"running: compose project {', '.join(running)}, stop it first"
