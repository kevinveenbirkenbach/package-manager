from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import repeat
from typing import Any, NamedTuple

from pkgmgr.actions.repository._parallel import run_on_repos
from pkgmgr.actions.repository.guards.incoming import (
    fetch_incoming,
    refuse_dropped,
    split_pull_args,
)
from pkgmgr.actions.repository.guards.signed import signed_incoming
from pkgmgr.core.git.commands import pull_args
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.repository.dir import resolve_repo_dir, warn_not_cloned
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.signed_state import followed_keys
from pkgmgr.core.repository.verify import verify_repository

Repository = dict[str, Any]


@dataclass(frozen=True)
class PullOptions:
    """
    Attributes:
        extra_args: arguments for `git pull`.
        no_verification: merge without a look at the `verified` pins.
        preview: print the git commands instead of running them.
        jobs: how many repositories are fetched and pulled at once.
        silent: ask nothing and skip a repository that is not what it pins.
    """

    extra_args: list[str]
    no_verification: bool
    preview: bool
    jobs: int
    silent: bool = False


class _Incoming(NamedTuple):
    """
    Attributes:
        commits: Full hashes of the commits to merge, the fetched ones or their
            newest signed state; none when the checkout has them.
        objections: Why they are not what the repository pins.
        failure: Why there is nothing to merge.
        tip: Full hash of the fetched commit.
        note: What the user is told before the merge.
    """

    commits: list[str]
    objections: list[str]
    failure: str = ""
    tip: str = ""
    note: str = ""


def _pull_one(repo_dir: str, extra_args: list[str], preview: bool) -> tuple[bool, str]:
    try:
        pull_args(extra_args, cwd=repo_dir, preview=preview)
        return (True, "")
    except GitBaseError as exc:
        return (False, str(exc))


def _fetch_and_verify(
    repo: Repository,
    repo_dir: str,
    fetch_args: list[str],
) -> _Incoming:
    try:
        commits = fetch_incoming(repo_dir, fetch_args)
        if followed_keys(repo):
            signed, errors, note = signed_incoming(repo, repo_dir, commits)
            return _Incoming(signed, errors, tip=commits[0], note=note)
        checks = [verify_repository(repo, repo_dir, commit=c) for c in commits]
    except GitBaseError as exc:
        return _Incoming([], [], str(exc))
    errors = [err for _, errs, _, _ in checks for err in errs]
    return _Incoming(commits, errors, tip=commits[0])


def _fetch_and_verify_all(
    candidates: list[tuple[Repository, str, str]],
    fetch_args: list[str],
    jobs: int,
) -> dict[str, _Incoming]:
    """
    Fetch and verify every candidate with a "verified" entry (parallel if
    ``jobs > 1``).

    Returns the result for each repository directory.
    """
    pinned = {rd: repo for repo, _ident, rd in candidates if repo.get("verified")}
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as executor:
        results = executor.map(
            _fetch_and_verify, pinned.values(), pinned, repeat(fetch_args)
        )
        return dict(zip(pinned, results))


def _pull_verified(
    repo_dir: str, merge_args: list[str], incoming: _Incoming
) -> tuple[bool, str]:
    if incoming.failure:
        return (False, incoming.failure)
    if not incoming.commits:
        return (True, "")
    try:
        refuse_dropped(repo_dir, merge_args, incoming.commits[0], incoming.tip)
    except GitBaseError as exc:
        return (False, str(exc))
    return _pull_one(repo_dir, [*merge_args, ".", *incoming.commits], False)


def _is_dry_run(extra_args: list[str]) -> bool:
    """
    Args:
        extra_args: arguments for `git pull`.

    Returns:
        Whether it shall only show what it would do. git takes the option
        shortened as well, down to the letters no other option starts with.
    """
    asked = [word for word in extra_args if word.startswith(("--dr", "--no-dr"))]
    return "".join(asked[-1:]).startswith("--dr")


def _is_approved(ident: str, incoming: _Incoming | None, silent: bool) -> bool:
    if incoming is None:
        return True
    if incoming.note:
        print(f"{ident}: {incoming.note}")
    if not incoming.objections:
        return True
    print(f"Warning: Verification failed for {ident}:")
    for err in incoming.objections:
        print(f"  - {err}")
    if not silent and confirmed("Proceed with 'git pull'?"):
        return True
    print(f"Skipping the pull of {ident}.")
    return False


def _present(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
) -> list[tuple[Repository, str, str]]:
    """
    Returns:
        Each repository that is cloned, with its identifier and directory; the
        others are reported.
    """
    present = []
    for repo in selected_repos:
        ident = get_repo_identifier(repo, all_repos)
        rd = resolve_repo_dir(repositories_base_dir, repo)
        if os.path.exists(rd):
            present.append((repo, ident, rd))
        else:
            warn_not_cloned(ident, rd)
    return present


def pull_with_verification(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
    options: PullOptions,
) -> None:
    """
    Execute `git pull` for each repository with verification.

    - A repository with a "verified" entry is fetched first (in parallel when
      ``jobs > 1``), the fetched commit is verified, and exactly that commit is
      merged. When the entry pins keys, that is the newest signed state. A
      preview and a `--dry-run` bring in nothing, so they skip that.
    - Interactive prompts for failed verifications are handled serially on the
      main thread after parallel verification completes.
    - Approved repos are then pulled in parallel when ``jobs > 1``.
    - On any pull failure, prints a summary and exits with status 1, which a
      declined or skipped pull does as well.
    """
    candidates = _present(selected_repos, repositories_base_dir, all_repos)
    extra_args, preview, jobs = options.extra_args, options.preview, options.jobs
    fetch_args, merge_args = split_pull_args(extra_args)
    verified: dict[str, _Incoming] = {}
    if not (preview or options.no_verification or _is_dry_run(extra_args)):
        verified = _fetch_and_verify_all(candidates, fetch_args, jobs)

    def pull(repo_dir: str) -> tuple[bool, str]:
        if repo_dir in verified:
            return _pull_verified(repo_dir, merge_args, verified[repo_dir])
        return _pull_one(repo_dir, extra_args, preview)

    approved = [
        (ident, rd)
        for _repo, ident, rd in candidates
        if _is_approved(ident, verified.get(rd), options.silent)
    ]
    run_on_repos(approved, pull, jobs=jobs, op_name="pull")
    if len(approved) < len(candidates):
        sys.exit(1)
