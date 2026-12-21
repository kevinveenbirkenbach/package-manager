from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

AUTHOR = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.org",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.org",
}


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


def isolated_root(case: unittest.TestCase, env: dict[str, str]) -> str:
    """
    Args:
        case: the test whose cleanups remove the directory and restore the
            working directory and environment.
        env: variables set over the environment, from which every GIT_*
            variable is dropped.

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
    kept = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    cache = os.path.join(root, "cbm-cache")
    environ = patch.dict(
        os.environ, {**kept, "CBM_CACHE_DIR": cache, **env, "HOME": home}, clear=True
    )
    environ.start()
    case.addCleanup(environ.stop)
    return root
