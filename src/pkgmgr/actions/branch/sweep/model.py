from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from ..gc_forge import ForgeFacts

Registrations = tuple[str, dict[str, list[str]]]
Tracking = tuple[str | None, int | None, int | None, bool]
Snapshot = tuple[
    dict[str, str],
    dict[str, dict[str, str]],
    dict[int, str],
    dict[str, Tracking],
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
REMOTE_SCOPES = ("branch", "all", "purge")
REMOTE_BRANCH = "remote-branch:"
COMPOSE_DOWN = "compose-down:"
VOLUMES = "volumes:"
HOST_PRUNE = "docker-prune"
STOPPED = ("created", "exited", "dead")
ARCHIVE = "archive/"
NOT_LINKED = "not a linked worktree of this repository"
FETCH_FAILED = "fetch failed: the merge verdict may rest on stale remote refs"
DOCKER_UNAVAILABLE = "docker unavailable"
MERGE_CHECK_FAILED = "merge check failed"
STATUS_FAILED = "status failed"
IGNORED_UNREADABLE = "ignored paths unreadable"
HOLDS_UNREADABLE = "holds unreadable"
MOUNTS_UNREADABLE = "mount table unreadable"
NOT_READ = (
    MERGE_CHECK_FAILED,
    STATUS_FAILED,
    IGNORED_UNREADABLE,
    HOLDS_UNREADABLE,
    MOUNTS_UNREADABLE,
)
FORGE_UNAVAILABLE = "forge unavailable"
FORGE_UNANSWERED = "forge did not answer"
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
    state: str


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


def tree_options(
    source: Callable[[dict[str, str]], ForgeFacts],
    hooks: dict[str, dict[str, list[str]]],
) -> PlanOptions:
    """
    Args:
        source: remote name -> URL to forge facts.
        hooks: as PlanOptions takes them; a scan runs none.

    Returns:
        The plan options of a tree scan: scope `all` with activity, no fetch,
        no merged-into lines, sizes or age limit.
    """
    return PlanOptions(
        merged_into=[],
        sizes=False,
        min_age=None,
        scope="all",
        activity=True,
        hooks=hooks,
        fetch=False,
        forge_source=source,
    )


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
    """
    Attributes:
        changes: digest of the worktree's changed paths, their sizes and times;
            a later edit gives another one. None without a change.
    """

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
    changes: str | None = None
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

    @property
    def unchecked(self) -> bool:
        """
        Whether it stays because something could not be read, so that nobody
        knows if it could go; not for a forge that did not answer, because a
        cleanup without a network is no failure.
        """
        if (self.skip or "").startswith((FETCH_FAILED, DOCKER_UNAVAILABLE)):
            return bool(self.actions)
        return not self.eligible and (self.skip or self.reason).startswith(NOT_READ)

    def matches(self, name: str) -> bool:
        return name == self.branch or (
            self.worktree is not None and os.path.abspath(name) == self.worktree
        )


@dataclass
class Repo:
    """
    Attributes:
        bases: branch names a pull request must have been merged into to count
            as merged: the default and the merged-into lines.
        kept_remotes: why no branch is deleted on a remote, by remote.
    """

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
    bases: set[str] = field(default_factory=set)
    kept_remotes: dict[str, str] = field(default_factory=dict)
    fetch_failed: bool = False
    refused: str | None = None
    common: str = ""
    opted_out: set[str] = field(default_factory=set)
    upstreams: set[tuple[str, str]] = field(default_factory=set)

    def may_hold(self, name: str) -> bool:
        return any(item.matches(name) for item in self.items)


@dataclass(frozen=True)
class Candidate:
    repo: Repo
    item: Item
    tree: Worktree | None
    checkout: bool
    snapshot: Snapshot
