from __future__ import annotations

import os
import shlex
import sys
from collections import deque
from collections.abc import Iterator
from itertools import repeat
from subprocess import Popen
from typing import Any

from pkgmgr.core.command.run import run_command, start_command
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier

MAX_AHEAD = min(os.cpu_count() or 4, 8)


def _start(
    command: str, repo: dict[str, Any], repositories_base_dir: str
) -> Popen | None:
    if not all(repo.get(key) for key in ("provider", "account", "repository")):
        return None
    repo_dir = get_repo_dir(repositories_base_dir, repo)
    if not os.path.exists(repo_dir):
        return None
    try:
        return start_command(command, repo_dir)
    except OSError:
        return None


def _started_ahead(
    command: str, repos: list[dict[str, Any]], repositories_base_dir: str
) -> Iterator[Popen | None]:
    """
    Args:
        command: a command that only reads and asks nothing.
        repos: the repositories it runs in.
        repositories_base_dir: the directory they live under.

    Yields:
        The started process of each repository in order, up to MAX_AHEAD of
        them running at once; None where the caller has to start the command
        or report the repository itself.
    """
    window: deque[Popen | None] = deque()
    for repo in repos:
        window.append(_start(command, repo, repositories_base_dir))
        if len(window) == MAX_AHEAD:
            yield window.popleft()
    yield from window


def exec_proxy_command(
    proxy_prefix: str,
    selected_repos,
    repositories_base_dir,
    all_repos,
    proxy_command: str,
    extra_args,
    preview: bool,
):
    """
    Execute a given proxy command with extra arguments for each repository.

    A plain `git status` runs in several repositories at once; its output still
    comes in the order of selected_repos.
    """
    error_repos = []
    max_exit_code = 0
    full_cmd = f"{proxy_prefix} {proxy_command} {' '.join(extra_args)}"
    reads_only = full_cmd == f"git status {shlex.join(extra_args)}"
    processes = (
        _started_ahead(full_cmd, selected_repos, repositories_base_dir)
        if reads_only and not preview
        else repeat(None)
    )

    for repo, process in zip(selected_repos, processes):
        repo_identifier = get_repo_identifier(repo, all_repos)
        repo_dir = get_repo_dir(repositories_base_dir, repo)

        if not os.path.exists(repo_dir):
            print(f"Repository directory '{repo_dir}' not found for {repo_identifier}.")
            continue

        try:
            run_command(full_cmd, cwd=repo_dir, preview=preview, process=process)
        except SystemExit as e:
            print(
                f"[ERROR] Command failed in {repo_identifier} with exit code {e.code}."
            )
            error_repos.append((repo_identifier, e.code))
            max_exit_code = max(max_exit_code, e.code)

    if error_repos:
        print("\nSummary of failed commands:")
        for repo_identifier, exit_code in error_repos:
            print(f"- {repo_identifier} failed with exit code {exit_code}")
        sys.exit(max_exit_code)
