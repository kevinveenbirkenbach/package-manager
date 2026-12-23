from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass

from pkgmgr.actions.branch.gc import (
    REFUSAL,
    _describe,
    _process_cwds,
    host_pid_namespace,
    human_size,
)

from .docker_items import delete_docker, docker_items
from .git_items import delete_worktree, git_items
from .graph_items import delete_graph, graph_items
from .levels import HIGH, LEVELS, LOW, rank
from .sources import DELETERS, extra_items
from .tmp_items import delete_tmp, read_owners, tmp_items

DOCKER_KINDS = ("image", "build-cache", "container")
NO_HOST_NS = "process and lock checks unavailable: not in the host PID namespace"
INCLUDE_ONLY_GIT = (
    "--branch selects git items only; docker, scratch and graph items stay out "
    "of the plan"
)
PICK_HIGH = "refused: planned high; --pick removes only low and medium items"


@dataclass(frozen=True)
class RiskRequest:
    """
    Args:
        level: print the git, docker, scratch and graph items up to this risk;
            apply needs `low`.
        apply: delete exactly the low items of the same plan, each
            re-checked right before.
        as_json: print the plan as JSON instead of text lines.
        owners_file: optional JSON object of scratch path -> task status.
        include: only git items whose branch or worktree path matches; when
            set, docker, scratch and graph items are neither planned nor
            deleted.
        exclude: drop git items whose branch or worktree path matches.
        merged_into: integration lines (refs) that also count as merged.
        sizes: measure each worktree's disk usage into the plan.
        min_age: skip git items younger than this many hours.
        hooks: pinned hooks by managed repository root realpath.
        tmp_root: the scratch directory whose direct children are listed.
        picks: `kind:name` keys of low or medium plan items to delete, each
            re-checked by its source right before; a high or unknown key
            stops every delete of the run.
    """

    level: str
    apply: bool
    as_json: bool
    owners_file: str | None
    include: list[str]
    exclude: list[str]
    merged_into: list[str]
    sizes: bool
    min_age: float | None
    hooks: dict[str, dict[str, list[str]]]
    tmp_root: str
    picks: tuple[str, ...]


def _totals(entries: list[dict]) -> dict:
    return {
        level: {
            "count": sum(e["risk"] == level for e in entries),
            "size_bytes": sum(
                e["size_bytes"]
                for e in entries
                if e["risk"] == level and e["size_bytes"] is not None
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
    owners_file: str | None,
    now: float,
) -> str:
    try:
        if entry["kind"] in DELETERS:
            return DELETERS[entry["kind"]](entry, now)
        if entry["kind"] in DOCKER_KINDS:
            return delete_docker(entry, now)
        if entry["kind"] == "tmp":
            return delete_tmp(entry, read_owners(owners_file), now, _process_cwds())
        if entry["kind"] == "worktree":
            repo, it = git_by_name[(entry["repo"], entry["name"])]
            return delete_worktree(repo, it)
        if entry["kind"] == "graph":
            return delete_graph(entry)
    except (subprocess.CalledProcessError, OSError, RuntimeError, ValueError) as exc:
        return f"failed: {_describe(exc)}"
    return f"skipped: {entry['kind']} is never deleted as low"


def _refusal(request: RiskRequest, host_ns: bool) -> str | None:
    if request.apply and request.level != LOW:
        return "Refusing: --apply removes only low items; use --risk low"
    if (request.apply or request.picks) and not host_ns:
        return REFUSAL
    return None


def _git_options(request: RiskRequest) -> dict:
    return {
        "merged_into": request.merged_into,
        "sizes": request.sizes,
        "min_age": request.min_age,
        "activity": False,
        "hooks": request.hooks,
        "fetch": False,
    }


def _host_items(
    request: RiskRequest,
    repo_roots: list[str],
    owners: dict[str, str],
    now: float,
    host_ns: bool,
) -> tuple[list[dict], list[str]]:
    notes = [] if host_ns else [NO_HOST_NS]
    if request.include:
        return [], [*notes, INCLUDE_ONLY_GIT]
    docker, docker_warnings = docker_items(now)
    cwds = _process_cwds() if host_ns else {}
    scratch = tmp_items(request.tmp_root, owners, now, cwds)
    graphs, graph_warnings = graph_items()
    extra, extra_warnings = extra_items(repo_roots, now)
    return [*docker, *scratch, *graphs, *extra], [
        *notes,
        *docker_warnings,
        *graph_warnings,
        *extra_warnings,
    ]


def pick_key(entry: dict) -> str:
    return f"{entry['kind']}:{entry['name']}"


def unknown_picks(entries: list[dict], picks: tuple[str, ...]) -> list[str]:
    known = {pick_key(entry) for entry in entries}
    return [
        f"failed: pick {key} is not in the plan" for key in picks if key not in known
    ]


def refuse_high_picks(entries: list[dict], picks: tuple[str, ...]) -> list[str]:
    """
    Args:
        entries: the plan items; every picked high item gets its refusal
            as result.
        picks: the `kind:name` keys of --pick.

    Returns:
        One refusal line per picked item the plan rates high.
    """
    picked = set(picks)
    refusals = []
    for entry in entries:
        if entry["risk"] == HIGH and pick_key(entry) in picked:
            entry["result"] = PICK_HIGH
            refusals.append(
                f"Refusing: pick {pick_key(entry)} is planned high; --pick "
                "removes only low and medium items, nothing was removed"
            )
    return refusals


def _apply(entries: list[dict], git: list, request: RiskRequest, now: float) -> None:
    git_by_name = {(e["repo"], e["name"]): (repo, it) for repo, it, e in git}
    picked = set(request.picks)
    for entry in entries:
        if (request.apply and entry["risk"] == LOW) or pick_key(entry) in picked:
            entry["result"] = _delete(entry, git_by_name, request.owners_file, now)
            print(
                f"[gc] {entry['kind']} {entry['name']}: {entry['result']}",
                file=sys.stderr,
            )


def _checked_apply(
    entries: list[dict], git: list, request: RiskRequest, now: float
) -> tuple[list[str], int | None]:
    """
    Args:
        entries: the plan items.
        git: the git items with their repository and item objects.
        request: the apply flag and the picks.
        now: epoch seconds the deletes re-check against.

    Returns:
        The warning lines of refused or unknown picks, and the exit code they
        force (2 for a high pick, 1 for an unknown one) or None when the
        apply ran or nothing was to apply.
    """
    missing = unknown_picks(entries, request.picks)
    refused = refuse_high_picks(entries, request.picks)
    for line in refused:
        print(line, file=sys.stderr)
    if refused:
        return [*missing, *refused], 2
    if missing:
        return missing, 1
    if request.apply or request.picks:
        _apply(entries, git, request, now)
    return [], None


def _undecided(request: RiskRequest, git: list) -> int:
    """
    Args:
        request: the apply flag.
        git: the git items with their repository and item objects.

    Returns:
        1 when an apply left a branch or worktree alone because something about
        it could not be read, else 0.
    """
    return int(request.apply and any(it.unchecked for _, it, _ in git))


def _report(
    request: RiskRequest,
    host_ns: bool,
    now: float,
    entries: list[dict],
    warnings: list[str],
) -> int:
    plan = {
        "host_pid_namespace": host_ns,
        "risk": request.level,
        "generated_at": now,
        "totals": _totals(entries),
        "items": [
            e
            for e in entries
            if rank(e["risk"]) <= rank(request.level) or e["result"] is not None
        ],
        "warnings": warnings,
    }
    print(json.dumps(plan, indent=2) if request.as_json else _render(plan))
    failed = any((e["result"] or "").startswith("failed") for e in entries)
    return 1 if failed else 0


def risk_cleanup(repo_roots: list[str], request: RiskRequest) -> int:
    """
    Args:
        repo_roots: main worktree roots of the repositories to scan.
        request: what to plan, print and apply.

    Returns:
        2 when refused, a high item picked included, 1 when a pick is not
        in the plan, an applied item failed, or a branch or worktree stayed
        because something could not be read, else 0.

    Raises:
        ValueError: for a level outside LEVELS.
    """
    if request.level not in LEVELS:
        raise ValueError(f"unknown risk {request.level!r}")
    host_ns = host_pid_namespace()
    refusal = _refusal(request, host_ns)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    try:
        owners = read_owners(request.owners_file)
    except (OSError, ValueError) as exc:
        print(f"Refusing: owner file: {_describe(exc)}", file=sys.stderr)
        return 2
    now = time.time()
    planned = git_items(
        repo_roots, request.include, request.exclude, _git_options(request)
    )
    if planned is None:
        return 2
    git, git_warnings, _ = planned
    host, host_warnings = _host_items(request, repo_roots, owners, now, host_ns)
    entries = [*(entry for _, _, entry in git), *host]
    notes, forced = _checked_apply(entries, git, request, now)
    code = _report(
        request, host_ns, now, entries, [*git_warnings, *host_warnings, *notes]
    )
    return max(code, _undecided(request, git)) if forced is None else forced
