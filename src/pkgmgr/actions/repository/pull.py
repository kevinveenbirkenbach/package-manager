from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Any, NamedTuple

from pkgmgr.actions.repository._parallel import BROKE_OFF, on_each, run_on_repos
from pkgmgr.actions.repository.guards.incoming import (
    fetch_incoming,
    forget_fetched,
    refuse_dropped,
    split_pull_args,
)
from pkgmgr.actions.repository.guards.signed import (
    NoSignedStateError,
    UnsignedExit,
    refuse_other_history,
    signed_incoming,
)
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
        no_verification: merge the newest commit, whatever the `verified` entry
            pins. When that pins keys and no commit, a signed state still has to
            exist.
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
        unsigned: Whether the failure is that no signed state is known.
    """

    commits: list[str]
    objections: list[str]
    failure: str = ""
    tip: str = ""
    note: str = ""
    unsigned: bool = False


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
    newest: bool,
) -> _Incoming:
    try:
        if followed_keys(repo):
            refuse_other_history(repo_dir)
        commits = fetch_incoming(repo_dir, fetch_args)
        if followed_keys(repo):
            signed, note = signed_incoming(repo, repo_dir, commits, newest)
            return _Incoming(signed, [], tip=commits[0], note=note)
        checks = [verify_repository(repo, repo_dir, commit=c) for c in commits]
    except NoSignedStateError as exc:
        return _Incoming([], [], f"{repo_dir}: {exc}", unsigned=True)
    except GitBaseError as exc:
        return _Incoming([], [], str(exc))
    errors = [err for _, errs, _, _ in checks for err in errs]
    return _Incoming(commits, errors, tip=commits[0])


def _fetch_and_verify_all(
    candidates: list[tuple[Repository, str, str]],
    fetch_args: list[str],
    jobs: int,
    newest: bool,
) -> dict[str, _Incoming]:
    """
    Fetch and verify every candidate with a "verified" entry (parallel if
    ``jobs > 1``). With ``newest`` those are only the ones that need a signed
    state, and their newest commit is taken when one exists.

    Returns the result for each repository directory.
    """
    pinned = {
        rd: repo
        for repo, _ident, rd in candidates
        if (followed_keys(repo) if newest else repo.get("verified"))
    }
    idents = {rd: ident for _repo, ident, rd in candidates}
    results = on_each(
        [(idents[rd], rd) for rd in pinned],
        lambda ref: _fetch_and_verify(pinned[ref[1]], ref[1], fetch_args, newest),
        jobs,
        "pull",
    )
    return {
        rd: result or _Incoming([], [], f"{rd}: the fetch {BROKE_OFF}")
        for rd, result in zip(pinned, results, strict=True)
    }


def _pull_verified(
    repo_dir: str, merge_args: list[str], incoming: _Incoming
) -> tuple[bool, str]:
    if incoming.failure:
        return (False, incoming.failure)
    if not incoming.commits:
        return (True, "")
    try:
        refuse_dropped(repo_dir, merge_args, incoming.commits[0], incoming.tip)
        forget_fetched(repo_dir)
    except GitBaseError as exc:
        return (False, str(exc))
    return _pull_one(repo_dir, [*merge_args, ".", *incoming.commits], False)


def _is_dry_run(extra_args: list[str]) -> bool:
    """
    Args:
        extra_args: arguments for `git pull`.

    Returns:
        Whether it shall only show what it would do. git takes the option
        shortened as well, down to the letters no other option starts with. With
        the opposite option beside it nobody can tell, because either word may be
        the value of another option.
    """
    return any(word.startswith("--dr") for word in extra_args) and not any(
        word.startswith("--no-dr") for word in extra_args
    )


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
      declined or skipped pull does as well. A repository without any signed
      state is such a failure, with ``no_verification`` too, and the exit is an
      UnsignedExit then.
    """
    candidates = _present(selected_repos, repositories_base_dir, all_repos)
    extra_args, preview, jobs = options.extra_args, options.preview, options.jobs
    fetch_args, merge_args = split_pull_args(extra_args)
    verified: dict[str, _Incoming] = {}
    dry_run = _is_dry_run(extra_args)
    if not (preview or dry_run):
        verified = _fetch_and_verify_all(
            candidates, fetch_args, jobs, options.no_verification
        )

    def pull(repo_dir: str) -> tuple[bool, str]:
        if repo_dir in verified:
            return _pull_verified(repo_dir, merge_args, verified[repo_dir])
        first = ["--dry-run"] if dry_run else []
        return _pull_one(repo_dir, [*first, *extra_args], preview)

    approved = [
        (ident, rd)
        for _repo, ident, rd in candidates
        if _is_approved(ident, verified.get(rd), options.silent)
    ]
    try:
        run_on_repos(approved, pull, jobs=jobs, op_name="pull")
    except SystemExit:
        if any(incoming.unsigned for incoming in verified.values()):
            raise UnsignedExit from None
        raise
    if len(approved) < len(candidates):
        sys.exit(1)
