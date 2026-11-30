from __future__ import annotations

import json
import subprocess
import sys
import time

from pkgmgr.actions.branch.gc import (
    REFUSAL,
    _describe,
    _process_cwds,
    host_pid_namespace,
    human_size,
)

from .docker_items import delete_docker, docker_items
from .git_items import delete_worktree, git_items
from .levels import LEVELS, LOW, rank
from .tmp_items import delete_tmp, read_owners, tmp_items

TMP_ROOT = "/tmp"
DOCKER_KINDS = ("image", "build-cache", "container")


def _totals(entries: list[dict]) -> dict:
    return {
        level: {
            "count": sum(e["risk"] == level for e in entries),
            "size_bytes": sum(
                e["size_bytes"] or 0 for e in entries if e["risk"] == level
            ),
        }
        for level in LEVELS
    }


def _render(plan: dict) -> str:
    lines = [f"== gc plan (risk up to {plan['risk']})"]
    for entry in plan["items"]:
        size = "-" if entry["size_bytes"] is None else human_size(entry["size_bytes"])
        line = (
            f"{entry['risk'].upper():<6} {entry['kind']:<11} {size:>8}  "
            f"{entry['name']}  {entry['reason']}"
        )
        lines.append(f"{line}  -> {entry['result']}" if entry["result"] else line)
    lines += [
        f"TOTAL  {level}: {t['count']} items, {human_size(t['size_bytes'])}"
        for level, t in plan["totals"].items()
    ]
    lines += [f"WARN   {warning}" for warning in plan["warnings"]]
    return "\n".join(lines)


def _delete(
    entry: dict,
    git_by_name: dict,
    owners: dict[str, str],
    now: float,
) -> str:
    try:
        if entry["kind"] in DOCKER_KINDS:
            return delete_docker(entry)
        if entry["kind"] == "tmp":
            return delete_tmp(entry, owners, now, _process_cwds())
        if entry["kind"] == "worktree":
            repo, it = git_by_name[(entry["repo"], entry["name"])]
            return delete_worktree(repo, it)
    except (subprocess.CalledProcessError, OSError, RuntimeError, ValueError) as exc:
        return f"failed: {_describe(exc)}"
    return f"skipped: {entry['kind']} is never deleted as low"


def risk_cleanup(
    repo_roots: list[str],
    *,
    level: str,
    apply: bool,
    as_json: bool,
    owners_file: str | None,
    include: list[str],
    exclude: list[str],
    merged_into: list[str],
    sizes: bool,
    min_age: float | None,
    hooks: dict[str, dict[str, list[str]]],
    tmp_root: str = TMP_ROOT,
) -> int:
    """
    Args:
        repo_roots: main worktree roots of the repositories to scan.
        level: print the git, docker and scratch items up to this risk;
            apply needs `low`.
        apply: delete exactly the low items of the same plan, each
            re-checked right before.
        as_json: print the plan as JSON instead of text lines.
        owners_file: optional JSON object of scratch path -> task status.
        include: only git items whose branch or worktree path matches.
        exclude: drop git items whose branch or worktree path matches.
        merged_into: integration lines (refs) that also count as merged.
        sizes: measure each worktree's disk usage into the plan.
        min_age: skip git items younger than this many hours.
        hooks: pinned hooks by managed repository root realpath.
        tmp_root: the scratch directory whose direct children are listed.

    Returns:
        2 when refused, 1 when an applied item failed, else 0.
    """
    if level not in LEVELS:
        raise ValueError(f"unknown risk {level!r}")
    if apply and level != LOW:
        print(
            "Refusing: --apply removes only low items; use --risk low", file=sys.stderr
        )
        return 2
    host_ns = host_pid_namespace()
    if apply and not host_ns:
        print(REFUSAL, file=sys.stderr)
        return 2
    try:
        owners = read_owners(owners_file)
    except (OSError, ValueError) as exc:
        print(f"Refusing: owner file: {_describe(exc)}", file=sys.stderr)
        return 2
    now = time.time()
    options = {
        "merged_into": merged_into,
        "sizes": sizes,
        "min_age": min_age,
        "activity": False,
        "hooks": hooks,
    }
    planned = git_items(repo_roots, include, exclude, options)
    if planned is None:
        return 2
    git, warnings, _ = planned
    docker, docker_warnings = docker_items(now)
    scratch = tmp_items(tmp_root, owners, now, _process_cwds() if host_ns else {})
    entries = [*(entry for _, _, entry in git), *docker, *scratch]
    if not host_ns:
        warnings.append(
            "process and lock checks unavailable: not in the host PID namespace"
        )
    git_by_name = {(e["repo"], e["name"]): (repo, it) for repo, it, e in git}
    if apply:
        for entry in entries:
            if entry["risk"] == LOW:
                entry["result"] = _delete(entry, git_by_name, owners, now)
                print(
                    f"[gc] {entry['kind']} {entry['name']}: {entry['result']}",
                    file=sys.stderr,
                )
    plan = {
        "host_pid_namespace": host_ns,
        "risk": level,
        "generated_at": now,
        "totals": _totals(entries),
        "items": [e for e in entries if rank(e["risk"]) <= rank(level)],
        "warnings": [*warnings, *docker_warnings],
    }
    print(json.dumps(plan, indent=2) if as_json else _render(plan))
    failed = any((e["result"] or "").startswith("failed") for e in entries)
    return 1 if failed else 0
