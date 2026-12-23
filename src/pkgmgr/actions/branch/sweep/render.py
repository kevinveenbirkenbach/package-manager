from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict

from pkgmgr.core.text import visible

from .model import COMPOSE_DOWN, HOST_PRUNE, LABELS, VOLUMES, Item, Repo

GOING_VOLUMES = "with its volumes"
KEPT_VOLUMES = "without its volumes, which its branch or another checkout may need"


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("K", "M", "G"):
        value /= 1024
        if value < 1024:
            return f"{value:.1f}{unit}"
    return f"{value / 1024:.1f}T"


def _label(item: Item) -> str:
    if item.skip and (item.actions or item.state == "merged-clean"):
        return "SKIP"
    if item.actions:
        return "REMOVE" if item.state in ("unmerged", "dirty") else "DELETE"
    return "KEEP" if item.state == "merged-clean" else LABELS[item.state]


def _stack(item: Item, project: str) -> str:
    if item.skip or f"{COMPOSE_DOWN}{project}" not in item.actions:
        return f"stack {project}"
    emptied = f"{VOLUMES}{project}" in item.actions
    return f"stack {project} {GOING_VOLUMES if emptied else KEPT_VOLUMES}"


def _tree_facts(item: Item) -> list[str]:
    facts = []
    if item.worktree and item.state != "stale":
        facts.append(f"worktree {item.worktree}")
    if item.size_bytes is not None:
        facts.append(f"size {human_size(item.size_bytes)}")
    facts += [_stack(item, project) for project in item.compose_projects]
    if HOST_PRUNE in item.actions and not item.skip:
        facts.append("then the dangling docker images and build cache of this host")
    return facts


def _line(item: Item) -> str:
    facts = [item.reason]
    if item.skip and item.state != "protected":
        facts.append(item.skip)
    if item.unpushed:
        facts.append(f"{item.unpushed} commits on no remote")
    facts += _tree_facts(item)
    if item.remotes:
        facts.append("remotes " + ", ".join(item.remotes))
    line = f"{_label(item):<8} {item.branch or item.worktree}  {'; '.join(facts)}"
    return visible(f"{line}  -> {item.result}" if item.result else line)


def _render(
    repos: list[Repo], host_ns: bool, chosen: Callable[[Item], bool], as_json: bool
) -> None:
    if as_json:
        print(
            json.dumps(
                {
                    "host_pid_namespace": host_ns,
                    "repos": [
                        {
                            "repo": repo.repo,
                            "default": repo.default,
                            "merged_into": list(repo.lines),
                            "warnings": repo.warnings,
                            "items": [asdict(i) for i in repo.items if chosen(i)],
                        }
                        for repo in repos
                    ],
                },
                indent=2,
            )
        )
        return
    for repo in repos:
        print(f"== {repo.repo} (default {repo.default})")
        for warning in repo.warnings:
            print(f"WARN     {warning}")
        for item in repo.items:
            if chosen(item):
                print(_line(item))
    if not host_ns:
        print(
            "WARN     process and lock checks unavailable: "
            "not in the host PID namespace"
        )
