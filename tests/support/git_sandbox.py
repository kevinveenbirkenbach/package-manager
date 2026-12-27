from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from typing import NamedTuple
from unittest.mock import patch

from pkgmgr.core.git.run import SCAN_FLAGS

AUTHOR = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.org",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.org",
}
START = 1_700_000_000
GITLINK = "160000 "


def git(cwd: str, *args: str) -> str:
    """
    Args:
        cwd: the repository to run in.
        args: the git arguments; signing and auto maintenance stay off and
            AUTHOR applies; under the geometric maintenance strategy a
            fetch or commit would start a detached worktree-prune once more
            than one registration is prunable and race a fixture's aged
            registrations away.

    Returns:
        The stripped standard output.
    """
    return subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "maintenance.auto=false", *args],
        cwd=cwd,
        env={**os.environ, **AUTHOR},
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def origin_and_repo(root: str) -> tuple[str, str]:
    """
    Args:
        root: the directory that holds both repositories.

    Returns:
        The paths of the bare `origin.git` and of `repo`, whose `main`
        tracks origin and carries one pushed commit adding `init.txt`.
    """
    origin = os.path.join(root, "origin.git")
    repo = os.path.join(root, "repo")
    git(root, "init", "--bare", "-b", "main", origin)
    git(root, "init", "-b", "main", repo)
    git(repo, "remote", "add", "origin", origin)
    with open(os.path.join(repo, "init.txt"), "w") as fh:
        fh.write("init")
    git(repo, "add", "init.txt")
    git(repo, "commit", "-m", "init")
    git(repo, "push", "-u", "origin", "main")
    return origin, repo


def removed_submodule(tree: str, origin: str) -> str:
    """
    Args:
        tree: a checkout that gets a submodule and loses it again.
        origin: the repository the submodule comes from.

    Returns:
        The directory that still has the submodule's git history.
    """
    allow = "protocol.file.allow=always"
    git(tree, "-c", allow, "submodule", "add", "--quiet", origin, "lib")
    for path in ("lib", ".gitmodules"):
        git(tree, "rm", "-f", "--quiet", path)
    return os.path.join(git(tree, "rev-parse", "--absolute-git-dir"), "modules")


def plant_hook(git_dir: str, name: str, marker: str) -> None:
    """
    Args:
        git_dir: the git directory that gets the hook.
        name: the hook's file name.
        marker: the file the hook creates when git runs it.
    """
    hooks = os.path.join(git_dir, "hooks")
    os.makedirs(hooks, exist_ok=True)
    path = os.path.join(hooks, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"#!/bin/sh\ntouch '{marker}'\n")
    os.chmod(path, 0o700)


def isolated_root(case: unittest.TestCase, env: dict[str, str]) -> str:
    """
    Args:
        case: the test whose cleanups remove the directory and restore the
            working directory and environment.
        env: variables set over the environment, from which every GIT_*
            variable and XDG_CONFIG_HOME are dropped.

    Returns:
        The realpath of a fresh temporary directory, now the working
        directory, whose empty `home` child is HOME and whose `cbm-cache`
        child is CBM_CACHE_DIR unless env sets it.
    """
    scratch = tempfile.TemporaryDirectory()
    case.addCleanup(scratch.cleanup)
    root = os.path.realpath(scratch.name)
    case.addCleanup(os.chdir, os.getcwd())
    os.chdir(root)
    home = os.path.join(root, "home")
    os.makedirs(home)
    outside = ("GIT_", "XDG_CONFIG_HOME")
    kept = {k: v for k, v in os.environ.items() if not k.startswith(outside)}
    cache = os.path.join(root, "cbm-cache")
    environ = patch.dict(
        os.environ, {**kept, "CBM_CACHE_DIR": cache, **env, "HOME": home}, clear=True
    )
    environ.start()
    case.addCleanup(environ.stop)
    return root


class Commit(NamedTuple):
    """
    Attributes:
        name: how later commits and the caller call it.
        parents: the names of its parents.
        files: path -> content; content that starts with GITLINK is a
            submodule commit.
        minute: its commit date in minutes after START.
    """

    name: str
    parents: list[str]
    files: dict[str, str]
    minute: int


def _change(path: str, content: str) -> str:
    if content.startswith(GITLINK):
        return f"M {content} {path}\n"
    return f"M 100644 inline {path}\ndata {len(content.encode())}\n{content}\n"


def add_history(repo: str, commits: list[Commit]) -> dict[str, str]:
    """
    Args:
        repo: the repository that gets the commits; no branch moves.
        commits: the commits, each after its parents.

    Returns:
        The id of each commit by its name.
    """
    marks = {commit.name: place for place, commit in enumerate(commits, 1)}
    stream = []
    for commit in commits:
        words = ["from", *["merge"] * len(commit.parents)]
        stream += [
            f"commit refs/import/all\nmark :{marks[commit.name]}\n",
            f"committer t <t@example.org> {START + 60 * commit.minute} +0000\n",
            f"data {len(commit.name.encode())}\n{commit.name}\n",
            "" if commit.parents else f"from {'0' * 40}\n",
            *(f"{w} :{marks[p]}\n" for w, p in zip(words, commit.parents)),
            *(_change(path, content) for path, content in commit.files.items()),
        ]
    listing = os.path.join(repo, ".git", "import-marks")
    subprocess.run(
        ["git", "fast-import", "--quiet", "--force", f"--export-marks={listing}"],
        cwd=repo,
        input="".join(stream).encode(),
        check=True,
        capture_output=True,
    )
    with open(listing, encoding="utf-8") as fh:
        ids = dict(line.split() for line in fh)
    subprocess.run(["git", "update-ref", "-d", "refs/import/all"], cwd=repo, check=True)
    return {name: ids[f":{mark}"] for name, mark in marks.items()}


@contextmanager
def git_calls() -> Iterator[list[tuple[list[str], dict[str, str] | None]]]:
    """
    Yields:
        The arguments, without SCAN_FLAGS, and the environment of each git
        process started so far.
    """
    calls: list[tuple[list[str], dict[str, str] | None]] = []
    real = subprocess.run

    def _run(cmd: list[str], **options: object) -> object:
        if cmd[0] == "git":
            scan = cmd[1 : len(SCAN_FLAGS) + 1] == list(SCAN_FLAGS)
            args = cmd[len(SCAN_FLAGS) + 1 :] if scan else cmd[1:]
            calls.append((args, options.get("env")))
        return real(cmd, **options)

    with patch.object(subprocess, "run", _run):
        yield calls
