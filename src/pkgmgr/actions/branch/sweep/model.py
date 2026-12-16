from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from ..gc_forge import ForgeFacts

Registrations = tuple[str, dict[str, list[str]]]
Snapshot = tuple[
    dict[str, str],
    dict[str, dict[str, str]],
    dict[int, str],
    dict[str, tuple[str | None, int | None, int | None, bool]],
    Registrations,
    Callable[[], dict[str, list[str]] | Exception],
]

# PROC_PID_INIT_INO: only the initial PID namespace sees every process of the host.
INIT_PID_NAMESPACE = "pid:[4026531836]"
CLEANUP_IMAGE = "alpine:3.20"
COMPOSE_PROJECT = "com.docker.compose.project"
COMPOSE_WORKING_DIR = "com.docker.compose.project.working_dir"
LOCK_PID = re.compile(r"\bpid (\d+)")
TRACK = re.compile(r"(ahead|behind) (\d+)")
GITLINK = "160000"
STATUS_PATH_FIELD = {"1": 8, "2": 9, "u": 10, "?": 1}
LABELS = {
    "merged-clean": "DELETE",
    "unmerged": "KEEP",
    "dirty": "KEEP",
    "protected": "PROTECT",
    "stale": "STALE",
}
REFUSAL = (
    "Refusing: not in the host PID namespace (e.g. a sandbox), so running "
    "processes and worktree locks cannot be verified. Run it on the host."
)
SCOPES = ("worktree", "branch", "all", "purge", "local")
NOT_LINKED = "not a linked worktree of this repository"
FORGE_UNAVAILABLE = "forge unavailable"
NOT_UTF8 = "refused: git output (ref, remote or path names) is not UTF-8"
DELETE_MERGED_KEY = r"^branch\..*\.deletemerged$"
SHARED_STORES = ("refs", "packed-refs", "reftable", "logs", "logs/refs")
WALKED_STORES = ("refs", "reftable", "logs/refs")


@dataclass
class Worktree:
    path: str
    head: str | None
    branch: str | None
    locked: str | None
    prunable: bool
    main: bool


@dataclass
class Container:
    project: str
    working_dir: str
    image: str


@dataclass(frozen=True)
class PlanOptions:
    """
    Args:
        merged_into: integration lines (refs) that also count as merged; each
            is protected.
        sizes: measure each worktree's disk usage into size_bytes.
        min_age: skip items whose newest commit, worktree index or changed
            file is younger (hours).
        scope: one of SCOPES; decides which actions an item gets.
        activity: record last_activity on every item, not only under min_age.
        hooks: realpath of a managed repository's root -> hook name -> argv,
            as the CLI binds `worktree_hooks`; only the planned root's entry
            is used, and only while its git directory is its own.
        fetch: fetch every remote first; the tree scan reads the known refs
            only.
        forge_source: remote name -> URL to forge facts; fetch_forge_facts
            when None.
    """

    merged_into: list[str]
    sizes: bool
    min_age: float | None
    scope: str
    activity: bool
    hooks: dict[str, dict[str, list[str]]]
    fetch: bool = True
    forge_source: Callable[[dict[str, str]], ForgeFacts] | None = None


@dataclass(frozen=True)
class PlanTarget:
    """
    Args:
        root: main worktree root of the planned repository.
        containers: compose containers on the host; None when docker is
            unavailable.
        host_ns: whether this process runs in the host PID namespace.
        options: the plan options.
    """

    root: str
    containers: list[Container] | None
    host_ns: bool
    options: PlanOptions


@dataclass
class Item:
    branch: str | None
    worktree: str | None = None
    head: str | None = None
    detached: bool = False
    locked: str | None = None
    worktree_state: str | None = None
    staged: int | None = None
    unstaged: int | None = None
    untracked: int | None = None
    upstream: str | None = None
    ahead: int | None = None
    behind: int | None = None
    gone: bool = False
    local_sha: str | None = None
    remotes: dict[str, str] = field(default_factory=dict)
    compose_projects: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    state: str = ""
    merged: bool = False
    dirty: int = 0
    merged_by: str | None = None
    merged_into: str | None = None
    unpushed: int | None = None
    last_activity: int | None = None
    size_bytes: int | None = None
    skip: str | None = None
    actions: list[str] = field(default_factory=list)
    reason: str = ""
    result: str | None = None

    @property
    def eligible(self) -> bool:
        return self.skip is None and bool(self.actions)

    def matches(self, name: str) -> bool:
        return name == self.branch or (
            self.worktree is not None and os.path.abspath(name) == self.worktree
        )


@dataclass
class Repo:
    repo: str
    default: str
    remotes: list[str]
    protected: set[str]
    first_parent: set[str]
    urls: dict[str, str]
    forge: ForgeFacts
    containers: list[Container] | None
    host_ns: bool
    lines: dict[str, tuple[str, set[str]]]
    sizes: bool
    min_age: float | None
    scope: str
    activity: bool
    hooks: dict[str, list[str]]
    warnings: list[str] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    unsafe: list[str] = field(default_factory=list)
    fetch_failed: bool = False
    refused: str | None = None
    common: str = ""
    opted_out: set[str] = field(default_factory=set)
    upstreams: set[tuple[str, str]] = field(default_factory=set)

    def may_hold(self, name: str) -> bool:
        return any(item.matches(name) for item in self.items)
