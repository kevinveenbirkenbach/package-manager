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
from pkgmgr.core.git.run import SCAN_FLAGS
from pkgmgr.core.git.urls import redact_urls
from pkgmgr.core.repository.dir import resolve_repo_dir, warn_not_cloned
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.text import visible

MAX_AHEAD = 8
NO_PROMPT = {
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ASKPASS": "/bin/false",
    "GIT_SSH_COMMAND": "ssh -oBatchMode=yes",
    "GPG_TTY": "",
}
STATUS = ["git", "status"]


def _unattended(command: list[str]) -> list[str]:
    """
    Args:
        command: what the user asked for.

    Returns:
        A git status that starts no hook and no monitor of the repository; any
        other command as it is.
    """
    if command[:2] == STATUS:
        return ["git", *SCAN_FLAGS, *command[1:]]
    return command


def _start_status(extra_args: list[str], repo_dir: str) -> Popen | None:
    try:
        return Popen(
            _unattended([*STATUS, *extra_args]),
            cwd=repo_dir,
            env={**os.environ, **NO_PROMPT},
            stdin=DEVNULL,
            stdout=PIPE,
            stderr=PIPE,
        )
    except (OSError, ValueError):
        return None


def _clean_output(process: Popen) -> str | None:
    output, errors = process.communicate()
    if process.returncode or errors:
        return None
    return output.decode("utf-8", "replace")


def _start_each(
    extra_args: list[str], repos: list[dict[str, Any]], repositories_base_dir: str
) -> Iterator[Popen | None]:
    """
    Args:
        extra_args: arguments of `git status`.
        repos: the repositories it runs in.
        repositories_base_dir: the directory they live under.

    Yields:
        The started process of each repository, None where it cannot start.
        Ends before an entry the caller's run stops at.
    """
    for repo in repos:
        if not all(repo.get(key) for key in ("provider", "account", "repository")):
            return
        yield _start_status(extra_args, resolve_repo_dir(repositories_base_dir, repo))


def _status_ahead(processes: Iterator[Popen | None]) -> Iterator[Popen | None]:
    """
    Args:
        processes: starts the status of the next repository when asked for it.

    Yields:
        The process of each repository in order, with up to MAX_AHEAD running
        at once; None where the caller has to run the command itself.
    """
    window: deque[Popen | None] = deque()
    try:
        window.extend(islice(processes, MAX_AHEAD))
        while window:
            yield window[0]
            window.popleft()
            window.extend(islice(processes, 1))
        while True:
            yield None
    finally:
        for process in filter(None, window):
            with process:
                process.terminate()


def _run_in_turn(
    command: list[str], repo_dir: str, preview: bool, process: Popen | None
) -> None:
    """
    Args:
        command: the program with its arguments.
        repo_dir: the repository it runs in.
        preview: only print the command.
        process: the same command started ahead, or None. It runs again when
            it failed or wrote to stderr: started ahead, git may not fetch,
            and git, ssh and the pinentry of gpg may not prompt.

    Raises:
        SystemExit: The command failed.
    """
    if preview:
        run_command(command, cwd=repo_dir, preview=True)
        return
    told = visible(redact_urls(shlex.join(command)))
    print(f"Running in '{visible(repo_dir)}': {told}", flush=True)
    output = _clean_output(process) if process is not None else None
    if output is None:
        run_command(_unattended(command), cwd=repo_dir, announced=True)
    else:
        print(output, end="", flush=True)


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
    command = [*proxy_prefix.split(), proxy_command, *extra_args]
    reads_only = command[:2] == STATUS and not preview
    ahead = selected_repos if reads_only else []
    processes = _status_ahead(_start_each(extra_args, ahead, repositories_base_dir))

    for repo, process in zip(selected_repos, processes):
        repo_identifier = get_repo_identifier(repo, all_repos)
        repo_dir = resolve_repo_dir(repositories_base_dir, repo)

        if not os.path.exists(repo_dir):
            warn_not_cloned(repo_identifier, repo_dir)
            continue

        try:
            _run_in_turn(command, repo_dir, preview, process)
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
