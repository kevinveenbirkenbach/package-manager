from __future__ import annotations

import os
from urllib.parse import unquote

from ..errors import GitBaseError, GitRunError
from ..run import CALLER_CONFIG, run
from .local_config import UNSAFE_CONFIG, local_config

TRACKING_REFS = "refs/remotes/"
FILE_SCHEME = "file://"
RECEIVER_CONFIG = rf"{UNSAFE_CONFIG}|^core\.hookspath$"
UNREADABLE = "no git directory of its own that could be checked"
NO_URL = "its URL is missing or empty"


def _config_values(path: str, pattern: str) -> list[tuple[str, str]]:
    """
    Args:
        path: any directory inside the repository.
        pattern: `git config --get-regexp` pattern over the canonical key names.

    Returns:
        Every matching key and its value as git reads it, of every scope, with
        its whitespace and newlines intact.
    """
    try:
        out = run(
            ["config", "-z", "--get-regexp", pattern],
            cwd=path,
            scan=True,
            config_view=CALLER_CONFIG,
        )
    except GitRunError as exc:
        if exc.returncode == 1:
            return []
        raise
    records = [record.partition("\n") for record in out.split("\0") if record]
    return [(key, value) for key, _, value in records]


def fetch_hazards(path: str) -> list[str]:
    """
    List what makes a fetch of the repository more than a read of its remotes.

    Args:
        path: any directory inside the repository.

    Returns:
        The UNSAFE_CONFIG keys the repository itself sets, then every
        configured refspec that writes outside TRACKING_REFS: a fetch
        overwrites the local refs it maps to, and a prune deletes them.
    """
    refspecs = _config_values(path, r"^remote\..*\.fetch$")
    written = [(key, spec.partition(":")[2]) for key, spec in refspecs]
    return [
        *local_config(path, UNSAFE_CONFIG),
        *(
            f"{key} to {ref}"
            for key, ref in written
            if ref and not ref.startswith(TRACKING_REFS)
        ),
    ]


def _path_on_this_host(url: str) -> str | None:
    """
    Args:
        url: a remote's URL as configured.

    Returns:
        The path of the repository when git starts the other side of the
        connection on this host, by the rules of git's own connect code; else
        None.
    """
    if url.startswith(FILE_SCHEME):
        return f"/{unquote(url.removeprefix(FILE_SCHEME)).partition('/')[2]}"
    colon, slash = url.find(":"), url.find("/")
    return url if colon < 0 or 0 <= slash < colon else None


def _git_dirs(root: str) -> tuple[str, str]:
    """
    Args:
        root: the directory a remote's URL names on this host.

    Returns:
        The git directory and the common git directory of the repository that
        root itself holds, also with a space at their end: run strips only
        the flag read after them.

    Raises:
        GitBaseError: git finds no repository from there, or refuses it.
        OSError: the directory is missing or a file.
        ValueError: git answers for a repository above root, or its paths
            hold a newline.
    """
    nested = os.path.join(root, ".git")
    git_dir = nested if os.path.lexists(nested) else root
    found, common, _ = run(
        [
            "rev-parse",
            "--path-format=absolute",
            "--git-dir",
            "--git-common-dir",
            "--is-bare-repository",
        ],
        cwd=git_dir,
        scan=True,
    ).split("\n")
    if os.path.realpath(found) != os.path.realpath(git_dir):
        raise ValueError(f"{git_dir} is no git directory")
    return git_dir, common


def _receiver_hazards(root: str) -> list[str]:
    """
    Args:
        root: the directory a remote's URL names on this host.

    Returns:
        The config keys and hooks with which the repository there runs
        commands on a push, or UNREADABLE when root itself is none: git then
        tries further paths, which nobody checked.
    """
    try:
        git_dir, common = _git_dirs(root)
        keys = local_config(git_dir, RECEIVER_CONFIG)
        hooks = os.path.join(common, "hooks")
        names = sorted(os.listdir(hooks)) if os.path.isdir(hooks) else []
    except (GitBaseError, OSError, ValueError):
        return [UNREADABLE]
    return [
        *(f"config {key}" for key in keys),
        *(f"hook {name}" for name in names if not name.endswith(".sample")),
    ]


def _push_hazard(path: str, urls: list[str]) -> str | None:
    """
    Args:
        path: the main worktree root of the pushing repository.
        urls: the configured URLs and push URLs of one remote.

    Returns:
        What a push to the remote would run on this host, NO_URL when a URL
        is missing or empty, for which git reads files outside its config;
        else None.
    """
    if not urls or not all(urls):
        return NO_URL
    for local in filter(None, map(_path_on_this_host, urls)):
        found = _receiver_hazards(os.path.join(path, os.path.expanduser(local)))
        if found:
            return f"{local} is on this host and has {', '.join(found)}"
    return None


def push_hazards(path: str, remotes: list[str]) -> dict[str, str]:
    """
    Tell which remotes a push must not go to unattended.

    Args:
        path: the main worktree root of the pushing repository.
        remotes: the remotes to judge.

    Returns:
        The reason per held remote: every remote when fetch_hazards finds
        something, else each one whose repository lies on this host, where
        git runs its hooks and config commands as the caller.
    """
    shared = fetch_hazards(path) if remotes else []
    if shared:
        return dict.fromkeys(remotes, f"repository config sets {', '.join(shared)}")
    urls: dict[str, list[str]] = {remote: [] for remote in remotes}
    for key, url in _config_values(path, r"^remote\..*\.(push)?url$"):
        name = key.removeprefix("remote.").rpartition(".")[0]
        urls.setdefault(name, []).append(url)
    reasons = {remote: _push_hazard(path, urls[remote]) for remote in remotes}
    return {remote: reason for remote, reason in reasons.items() if reason}
