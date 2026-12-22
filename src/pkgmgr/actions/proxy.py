from __future__ import annotations

import os
import shlex
import sys
from collections import deque
from collections.abc import Iterator
from itertools import islice
from subprocess import DEVNULL, PIPE, Popen
from typing import Any

from pkgmgr.core.command.run import run_command
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier

MAX_AHEAD = 8
NO_PROMPT = {
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ASKPASS": "/bin/false",
    "GIT_SSH_COMMAND": "ssh -oBatchMode=yes",
    "GPG_TTY": "",
}


def _start_status(extra_args: list[str], repo_dir: str) -> Popen | None:
    try:
        return Popen(
            ["git", "status", *extra_args],
            cwd=repo_dir,
            env={**os.environ, **NO_PROMPT},
            stdin=DEVNULL,
            stdout=PIPE,
            stderr=PIPE,
            text=True,
        )
    except OSError:
        return None


def _clean_output(process: Popen | None) -> str | None:
    if process is None:
        return None
    try:
        output, errors = process.communicate()
    except UnicodeDecodeError:
        return None
    return None if process.returncode or errors else output


def _start_each(
    extra_args: list[str], repos: list[dict[str, Any]], repositories_base_dir: str
) -> Iterator[Popen | None]:
    """
    Args:
        extra_args: arguments of `git status`.
        repos: the repositories it runs in.
        repositories_base_dir: the directory they live under.

    Yields:
        The started process of each repository, None where its directory is
        missing. Ends before an entry the caller's run stops at.
    """
    for repo in repos:
        if not all(repo.get(key) for key in ("provider", "account", "repository")):
            return
        repo_dir = get_repo_dir(repositories_base_dir, repo)
        process = _start_status(extra_args, repo_dir)
        if process is None and os.path.exists(repo_dir):
            return
        yield process


def _status_ahead(processes: Iterator[Popen | None]) -> Iterator[str | None]:
    """
    Args:
        processes: starts the status of the next repository when asked for it.

    Yields:
        The output for each repository in order, with up to MAX_AHEAD running
        at once; None where the caller has to run the command itself. That is
        every status that failed or wrote to stderr: started ahead, git may
        not fetch, and git, ssh and the pinentry of gpg may not prompt.
    """
    window: deque[Popen | None] = deque()
    try:
        window.extend(islice(processes, MAX_AHEAD))
        while window:
            yield _clean_output(window[0])
            window.popleft()
            window.extend(islice(processes, 1))
        while True:
            yield None
    finally:
        for process in filter(None, window):
            with process:
                process.terminate()


def _reads_only(full_cmd: str, extra_args: list[str], preview: bool) -> bool:
    return not preview and full_cmd == f"git status {shlex.join(extra_args)}"


def exec_proxy_command(
    proxy_prefix: str,
    selected_repos,
    repositories_base_dir,
    all_repos,
    proxy_command: str,
    extra_args,
    preview: bool,
):
    """Execute a given proxy command with extra arguments for each repository."""
    error_repos = []
    max_exit_code = 0
    full_cmd = f"{proxy_prefix} {proxy_command} {' '.join(extra_args)}"
    ahead = selected_repos if _reads_only(full_cmd, extra_args, preview) else []
    outputs = _status_ahead(_start_each(extra_args, ahead, repositories_base_dir))

    for repo, output in zip(selected_repos, outputs):
        repo_identifier = get_repo_identifier(repo, all_repos)
        repo_dir = get_repo_dir(repositories_base_dir, repo)

        if not os.path.exists(repo_dir):
            print(f"Repository directory '{repo_dir}' not found for {repo_identifier}.")
            continue

        if output is not None:
            print(f"Running in '{repo_dir}': {full_cmd}")
            sys.stdout.writelines(output.splitlines(keepends=True))
            continue

        try:
            run_command(full_cmd, cwd=repo_dir, preview=preview)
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
