from __future__ import annotations

import os
import sys
from collections.abc import Callable
from typing import Any

from pkgmgr.core.repository.dir import resolve_repo_dir, warn_not_cloned
from pkgmgr.core.repository.identifier import get_repo_identifier

Repository = dict[str, Any]
RepoRef = tuple[str, str]
OpResult = tuple[bool, str]
RepoOp = Callable[[str], OpResult]
BROKE_OFF = "ended without a result. Run it again with --jobs 1."


def resolve_repos(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
) -> list[RepoRef]:
    """
    Resolve ``(identifier, repo_dir)`` pairs for ``selected_repos``.

    Repositories whose directory does not exist on disk are reported and
    skipped, matching the prior behavior of pull/push handlers.
    """
    resolved: list[RepoRef] = []
    for repo in selected_repos:
        ident = get_repo_identifier(repo, all_repos)
        rd = resolve_repo_dir(repositories_base_dir, repo)
        if not os.path.exists(rd):
            warn_not_cloned(ident, rd)
            continue
        resolved.append((ident, rd))
    return resolved


def on_each(
    repos: list[RepoRef], work: Callable[[RepoRef], Any], jobs: int, op_name: str
) -> list[Any]:
    """
    Args:
        repos: the repositories.
        work: does something with one of them. With several at once it runs in a
            process of its own, so only what it returns gets back.
        jobs: how many are under way at the same time.
        op_name: what is done, to name it when a program asks a question.

    Returns:
        What it returned for each, None where the process ended before.
    """
    if min(jobs, len(repos)) <= 1:
        return [work(ref) for ref in repos]
    from pkgmgr.actions.update.workers import side_by_side

    return side_by_side(
        lambda number: work(repos[number]),
        [set() for _ in repos],
        jobs,
        [f"[{op_name.upper()}] {ident}" for ident, _rd in repos],
    )


def _show_result(ident: str, result: OpResult) -> None:
    ok, msg = result
    print(f"[OK]   {ident}" if ok else f"[FAIL] {ident}")
    for line in [] if ok else msg.splitlines():
        print(f"       {line}")


def run_on_repos(
    repos: list[RepoRef],
    op: RepoOp,
    *,
    jobs: int,
    op_name: str,
) -> None:
    """
    Run ``op(repo_dir) -> (ok, msg)`` for each repo, optionally in parallel.

    - ``jobs == 1``: serial, quiet on success, prints ``msg`` on failure.
    - ``jobs  > 1``: each in a process of its own, one of which asks at a time.
      Prints a banner plus ``[OK]``/``[FAIL]`` per repo and a final summary.
    - Exits with status 1 if any operation failed.
    """
    effective_jobs = min(jobs, len(repos))
    is_parallel = effective_jobs > 1

    def work(ref: RepoRef) -> bool:
        ident, rd = ref
        result = op(rd)
        if is_parallel:
            _show_result(ident, result)
        elif not result[0]:
            print(result[1])
        return result[0]

    if is_parallel:
        print(
            f"[{op_name.upper()}] Running {len(repos)} {op_name}(s) with up to "
            f"{effective_jobs} parallel jobs..."
        )
    results = on_each(repos, work, effective_jobs, op_name)
    for (ident, _rd), result in zip(repos, results, strict=True):
        if result is None:
            _show_result(ident, (False, f"{op_name} {BROKE_OFF}"))
    failed = [ident for (ident, _rd), ok in zip(repos, results, strict=True) if not ok]
    if not failed:
        return
    if is_parallel:
        print(f"\n[SUMMARY] {len(failed)} of {len(repos)} {op_name}(s) failed:")
        for ident in failed:
            print(f"  - {ident}")
    sys.exit(1)
