from __future__ import annotations

import json
import sys
from typing import Any

from pkgmgr.actions.branch.sweep.holds.losses import (
    CHANGED,
    CLOSED,
    COMMITS,
    IGNORED,
    NEW,
    OPERATION,
    STASH,
    UNREADABLE,
    Loss,
)
from pkgmgr.actions.repository.guards.survey import (
    ABSENT,
    CLEAN,
    IN_GONE_WORKTREES,
    IN_LARGE_FILES,
    IN_SUBMODULES,
    NOT_READ,
    UNSAVED,
    Looked,
    Place,
    Repository,
    survey,
)
from pkgmgr.actions.repository.guards.unsaved import first_names
from pkgmgr.core.repository.dir import warn_not_cloned
from pkgmgr.core.text import visible

FAILED = 1
FOUND = 3
KINDS = {
    CHANGED: "files",
    NEW: "files",
    COMMITS: "commits",
    IGNORED: "ignored",
    STASH: "stash",
    OPERATION: "operation",
}
SAID = {
    CHANGED: "{names} {are} changed",
    NEW: "{names} {are} new",
    COMMITS: "not pushed: {names}",
    IGNORED: "ignored: {names}",
    STASH: "{names}",
    OPERATION: "{names}",
    CLOSED: "{names}",
    UNREADABLE: "unreadable: {names}",
}
BY_NAME = (CHANGED, NEW, COMMITS)


def _are(count: int) -> str:
    return "is" if count == 1 else "are"


def _grouped(losses: list[Loss], order: dict[str, str]) -> dict[str, list[Loss]]:
    """
    Args:
        losses: what a checkout holds.
        order: the kinds in the order of the result.

    Returns:
        The losses of each kind.

    Raises:
        ValueError: when a kind is missing in order, because the answer would
            keep quiet about it.
    """
    kinds = list(order)
    found: dict[str, list[Loss]] = {}
    for loss in sorted(losses, key=lambda loss: kinds.index(loss.kind)):
        found.setdefault(loss.kind, []).append(loss)
    return found


def _phrases(losses: list[Loss]) -> list[str]:
    phrases = []
    for kind, found in _grouped(losses, SAID).items():
        words = [visible(x.name if kind in BY_NAME else x.text) for x in found]
        names = first_names(words)
        phrases.append(SAID[kind].format(names=names, are=_are(len(words))))
    return phrases


def _lines(repo: Looked, width: int) -> list[str]:
    lines = []
    for place in repo.places:
        phrases = _phrases([*place.work, *place.unread])
        if not phrases:
            continue
        lines.append(f"{visible(repo.name):<{width}}  {'; '.join(phrases)}")
        if place.worktree is not None:
            lines.append(f"{'':<{width}}  in the worktree {visible(place.worktree)}")
    return lines


def _counts(repos: list[Looked]) -> list[str]:
    states = [repo.state for repo in repos]
    unread = states.count(NOT_READ)
    clean = states.count(CLEAN)
    absent = states.count(ABSENT)
    unsaved = states.count(UNSAVED)
    looked = len([repo for repo in repos if repo.cloned])
    return [
        f"Looked at {looked} {'repository' if looked == 1 else 'repositories'}.",
        f"{unsaved} {'holds' if unsaved == 1 else 'hold'} work that is only here.",
        *([f"{unread} could not be checked completely."] if unread else []),
        f"{clean} {_are(clean)} clean. {absent} {_are(absent)} not cloned.",
    ]


def _limits(repos: list[Looked]) -> list[str]:
    def _where(what: str) -> str:
        return ", ".join(visible(repo.name) for repo in repos if what in repo.unchecked)

    submodules, gone = _where(IN_SUBMODULES), _where(IN_GONE_WORKTREES)
    large = _where(IN_LARGE_FILES)
    return [
        f"Not checked: tags, submodules{f' ({submodules})' if submodules else ''},",
        *([f"files of Git LFS or git-annex ({large}),"] if large else []),
        *([f"worktrees whose folder is gone ({gone}),"] if gone else []),
        "ignored files such as data.sqlite and caches,",
        "folders that are in no config.",
    ]


def as_text(repos: list[Looked]) -> str:
    """
    Args:
        repos: what the survey found.

    Returns:
        A line for each checkout that holds work or cannot be read, the counts
        and what nobody checked. A character that would steer the terminal is
        a backslash escape.
    """
    printed = [repo for repo in repos if repo.state in (UNSAVED, NOT_READ)]
    width = max((len(visible(repo.name)) for repo in printed), default=0)
    lines = [line for repo in printed for line in _lines(repo, width)]
    return "\n".join(
        [*lines, *([""] if lines else []), *_counts(repos), *_limits(repos)]
    )


def _found(place: Place) -> list[dict[str, Any]]:
    named: dict[str, list[str]] = {}
    for kind, losses in _grouped(place.work, KINDS).items():
        names = [loss.name for loss in losses if loss.name is not None]
        named.setdefault(KINDS[kind], []).extend(names)
    return [{"kind": kind, "names": names} for kind, names in named.items()]


def _entry(repo: Looked) -> dict[str, Any]:
    unread = [
        loss.text if place.worktree is None else f"{place.directory}: {loss.text}"
        for place in repo.places
        for loss in place.unread
    ]
    return {
        "identifier": repo.identifier,
        "directory": repo.directory,
        "state": repo.state,
        **({"reason": "; ".join(unread)} if unread else {}),
        "places": [
            {"directory": place.directory, "losses": _found(place)}
            for place in repo.places
            if place.work
        ],
        "unchecked": repo.unchecked,
    }


def as_json(repos: list[Looked]) -> str:
    """
    Args:
        repos: what the survey found.

    Returns:
        Every repository with its state and every name that was found. All
        characters beyond ASCII are JSON escapes.
    """
    return json.dumps({"repositories": [_entry(repo) for repo in repos]}, indent=2)


def _fit(text: str, encoding: str | None) -> str:
    if encoding is None:
        return text
    return text.encode(encoding, "backslashreplace").decode(encoding)


def _warn_absent(repos: list[Looked]) -> bool:
    """
    Args:
        repos: what the survey found of the repositories the user named.

    Returns:
        Whether one is not cloned; each such one is named on stderr.
    """
    absent = [repo for repo in repos if repo.state == ABSENT]
    for repo in absent:
        warn_not_cloned(visible(repo.name), visible(repo.directory))
    return bool(absent)


def show_unsaved(
    selected: list[Repository],
    base_dir: str,
    all_repos: list[Repository],
    named: bool,
    json_wanted: bool,
) -> None:
    """
    Args:
        selected: the entries of the config to look at.
        base_dir: base directory of repositories without a `directory` setting.
        all_repos: every configured repository.
        named: whether the user named the repositories one by one.
        json_wanted: print JSON instead of text.

    Raises:
        SystemExit: with code 1 when a checkout or entry cannot be read or a
            named repository is not cloned, else 3 when one holds unsaved work.
    """
    repos = survey(selected, base_dir, all_repos)
    answer = as_json(repos) if json_wanted else as_text(repos)
    print(_fit(answer, sys.stdout.encoding))
    lacking = named and _warn_absent(repos)
    states = {repo.state for repo in repos}
    if lacking or NOT_READ in states:
        sys.exit(FAILED)
    if UNSAVED in states:
        sys.exit(FOUND)
