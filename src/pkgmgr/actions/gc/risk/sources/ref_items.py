from __future__ import annotations

import os
import re
import subprocess
import time

from pkgmgr.actions.branch.nofollow import canonical, remove_tree
from pkgmgr.actions.branch.sweep.probes import _config_read, _describe, _git
from pkgmgr.actions.branch.sweep.worktrees import _registrations, _worktrees
from pkgmgr.core.git.errors import GitRunError
from pkgmgr.core.git.queries import UNSAFE_CONFIG, local_config
from pkgmgr.core.git.run import (
    _STRICT_ENV,
    CALLER_CONFIG,
    END_OF_OPTIONS,
    SCAN_FLAGS,
    SCAN_TIMEOUT,
    _scan_env,
    run,
)

from ..levels import DAY_S, HIGH, LOW, MEDIUM, item, rank

WOULD_PRUNE = re.compile(r"^ \* \[would prune\] (.+)$")
REMOTES_PREFIX = "refs/remotes/"
PRUNE_EXPIRE_KEY = "gc.worktreePruneExpire"
DEFAULT_PRUNE_EXPIRE = "3.months.ago"
EXPIRE_ALL = ("now", "all")
APPROXIDATE = re.compile(
    r"(\d+)[.\s]+(second|minute|hour|day|week|month|year)s?(?:[.\s]+ago)?"
)
UNIT_S = {
    "second": 1,
    "minute": 60,
    "hour": 3600,
    "day": DAY_S,
    "week": 7 * DAY_S,
    "month": 31 * DAY_S,
    "year": 366 * DAY_S,
}
ADMIN_FILES = ("", "gitdir", "index", "HEAD", os.path.join("logs", "HEAD"))
NO_PROMPT_ENV = {
    "GIT_SSH_COMMAND": "ssh -oBatchMode=yes -oConnectTimeout=10",
    "GIT_TERMINAL_PROMPT": "0",
}
SEPARATOR = "::"


def _prune_cutoff(expire: str, now: float) -> float | None:
    """
    Args:
        expire: a gc.worktreePruneExpire value: now, all, never or
            `<n>.<unit>[.ago]`; a month counts 31 days and a year 366.
        now: the current epoch time.

    Returns:
        The newest admin dir mtime git would prune, or None (never) for
        never and any form this parser does not know.
    """
    value = expire.strip().lower()
    if value in EXPIRE_ALL:
        return now
    match = APPROXIDATE.fullmatch(value)
    if match is None:
        return None
    return now - int(match.group(1)) * UNIT_S[match.group(2)]


def _prune_expire(repo_root: str) -> str:
    try:
        return _config_read(
            ["config", "--get", PRUNE_EXPIRE_KEY], repo_root, CALLER_CONFIG
        )
    except GitRunError as exc:
        if exc.returncode == 1:
            return DEFAULT_PRUNE_EXPIRE
        raise


def _admin_mtime(gitdir: str) -> float | None:
    newest: float | None = None
    for name in ADMIN_FILES:
        try:
            mtime = os.lstat(os.path.join(gitdir, name)).st_mtime
        except FileNotFoundError:
            continue
        except OSError:
            return None
        newest = mtime if newest is None else max(newest, mtime)
    return newest


def _ref_tips(repo_root: str) -> dict[str, str]:
    out = _git(["for-each-ref", "--format=%(refname) %(objectname)"], repo_root)
    return dict(line.split(" ", 1) for line in out.splitlines())


def _kept_tips(repo_root: str, dropped: set[str]) -> set[str]:
    return {oid for ref, oid in _ref_tips(repo_root).items() if ref not in dropped}


def _only_here(repo_root: str, sha: str, kept: set[str]) -> int:
    revs = "\n".join([sha, *(f"^{oid}" for oid in sorted(kept))]) + "\n"
    out = run(
        ["rev-list", "--count", "--stdin"], cwd=repo_root, scan=True, input_text=revs
    )
    return int(out)


def _registration_risk(
    repo_root: str,
    gitdir: str,
    tree_head: str | None,
    kept: set[str],
    cutoff: tuple[str, float | None],
) -> tuple[str, str]:
    expire, newest = cutoff
    if tree_head is None or set(tree_head) == {"0"}:
        return HIGH, "HEAD unknown"
    if _only_here(repo_root, tree_head, kept):
        return HIGH, f"HEAD {tree_head} is reachable only through this registration"
    mtime = _admin_mtime(gitdir)
    if mtime is None:
        return MEDIUM, f"age of {gitdir} unreadable"
    if newest is None or mtime > newest:
        return MEDIUM, (
            f"changed within {PRUNE_EXPIRE_KEY} ({expire}): its checkout may "
            "sit in a container, a sandbox or on an unmounted disk"
        )
    return (
        LOW,
        f"checkout missing beyond {PRUNE_EXPIRE_KEY} ({expire}), HEAD on another ref",
    )


def _registration_items(
    repo_root: str, dropped: set[str]
) -> tuple[list[dict], list[str]]:
    trees = [t for t in _worktrees(repo_root) if not t.main and t.prunable]
    if not trees:
        return [], []
    base, claims = _registrations(repo_root)
    expire = _prune_expire(repo_root)
    cutoff = (expire, _prune_cutoff(expire, time.time()))
    kept = _kept_tips(repo_root, dropped)
    entries: list[dict] = []
    warnings: list[str] = []
    for tree in trees:
        ids = claims.get(os.path.join(tree.path, ".git"), [])
        if len(ids) != 1:
            warnings.append(f"{repo_root}: no single registration for {tree.path}")
            continue
        gitdir = os.path.join(base, ids[0])
        risk, reason = _registration_risk(repo_root, gitdir, tree.head, kept, cutoff)
        entries.append(
            item(
                "registration",
                gitdir,
                risk,
                reason,
                repo=repo_root,
                gitdir=gitdir,
                head=tree.head,
                branch=tree.branch,
            )
        )
    return entries, warnings


def _prune_dry_run(repo_root: str, remote: str) -> str:
    cmd = ["git", *SCAN_FLAGS, "remote", "prune", "--dry-run", END_OF_OPTIONS, remote]
    shown = f"git remote prune --dry-run {remote}"
    try:
        return subprocess.run(
            cmd,
            cwd=repo_root,
            env={**_scan_env(_STRICT_ENV.get()), **NO_PROMPT_ENV},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
            timeout=SCAN_TIMEOUT,
        ).stdout
    except subprocess.TimeoutExpired as exc:
        raise GitRunError(f"{shown}: timed out after {SCAN_TIMEOUT}s") from exc
    except subprocess.CalledProcessError as exc:
        raise GitRunError(f"{shown}: {(exc.stderr or '').strip()}") from exc


def _stale_refs(repo_root: str, remote: str) -> tuple[list[str], int]:
    """
    Args:
        repo_root: the repository.
        remote: the remote to dry-run the prune for.

    Returns:
        The full names of the stale refs under REMOTES_PREFIX, and the count
        of printed names left out because they start with `refs/` and may
        name a ref outside REMOTES_PREFIX, a local branch included.

    Raises:
        GitRunError: when the dry run fails or times out.
    """
    out = _prune_dry_run(repo_root, remote)
    names = [m.group(1) for m in map(WOULD_PRUNE.match, out.splitlines()) if m]
    refs = [REMOTES_PREFIX + name for name in names if not name.startswith("refs/")]
    return refs, len(names) - len(refs)


def _stale_sets(repo_root: str) -> tuple[dict[str, list[str]], list[str]]:
    unsafe = local_config(repo_root, UNSAFE_CONFIG)
    if unsafe:
        keys = ", ".join(unsafe)
        return {}, [
            f"{repo_root}: remote prune skipped: the repository config sets {keys}"
        ]
    stale: dict[str, list[str]] = {}
    warnings: list[str] = []
    for remote in _git(["remote"], repo_root).splitlines():
        try:
            stale[remote], ambiguous = _stale_refs(repo_root, remote)
        except GitRunError as exc:
            warnings.append(f"{repo_root}: remote {remote}: {_describe(exc)}")
            continue
        if ambiguous:
            warnings.append(
                f"{repo_root}: remote {remote}: {ambiguous} stale refs outside "
                f"{REMOTES_PREFIX} kept"
            )
    return stale, warnings


def _dropped(stale: dict[str, list[str]]) -> set[str]:
    return {ref for refs in stale.values() for ref in refs}


def _remote_items(repo_root: str, stale: dict[str, list[str]]) -> list[dict]:
    dropped = _dropped(stale)
    tips = _ref_tips(repo_root)
    kept = {oid for ref, oid in tips.items() if ref not in dropped}
    entries: list[dict] = []
    for remote, refs in stale.items():
        for ref in refs:
            sha = tips.get(ref)
            if sha is None:
                continue
            only = _only_here(repo_root, sha, kept)
            risk, reason = (
                (MEDIUM, f"commits {only} reachable only through this ref")
                if only
                else (LOW, f"gone on remote {remote}, commits on another ref")
            )
            entries.append(
                item(
                    "remote-ref",
                    f"{repo_root}{SEPARATOR}{ref}",
                    risk,
                    reason,
                    repo=repo_root,
                    remote=remote,
                    ref=ref,
                    sha=sha,
                )
            )
    return entries


def _repo_items(repo_root: str) -> tuple[list[dict], list[str]]:
    entries: list[dict] = []
    try:
        stale, warnings = _stale_sets(repo_root)
    except (GitRunError, OSError) as exc:
        stale, warnings = {}, [f"{repo_root}: {_describe(exc)}"]
    try:
        found, notes = _registration_items(repo_root, _dropped(stale))
        entries += found
        warnings += notes
    except (GitRunError, OSError) as exc:
        warnings.append(f"{repo_root}: {_describe(exc)}")
    try:
        entries += _remote_items(repo_root, stale)
    except GitRunError as exc:
        warnings.append(f"{repo_root}: {_describe(exc)}")
    return entries, warnings


def ref_items(repo_roots: list[str]) -> tuple[list[dict], list[str]]:
    """
    Args:
        repo_roots: main worktree roots of the repositories to scan.

    Returns:
        The plan items and the warnings for what could not be read. One
        item per prunable worktree registration: high when its HEAD is
        unknown or on no ref that this plan keeps, medium while its admin
        dir changed within gc.worktreePruneExpire, else low. One item per
        remote-tracking ref `git remote prune --dry-run` would remove, named
        `<repo>::<ref>`: low when another kept ref holds its commits, else
        medium; a printed name starting with `refs/` is kept with a warning.
        A repository whose config sets UNSAFE_CONFIG keys gets no remote
        prune; the prune runs without prompts and with a timeout.
    """
    entries: list[dict] = []
    warnings: list[str] = []
    for repo_root in repo_roots:
        found, notes = _repo_items(repo_root)
        entries += found
        warnings += notes
    return entries, warnings


def _riskier(fresh: dict, planned: dict) -> bool:
    return fresh["risk"] == HIGH or rank(fresh["risk"]) > rank(planned["risk"])


def _delete_registration(entry: dict) -> str:
    stale, _ = _stale_sets(entry["repo"])
    fresh, _ = _registration_items(entry["repo"], _dropped(stale))
    match = next((e for e in fresh if e["gitdir"] == entry["gitdir"]), None)
    if match is None:
        return "skipped: no longer a prunable registration"
    if _riskier(match, entry) or match["head"] != entry["head"]:
        return f"skipped: changed since plan ({match['reason']})"
    if not canonical(match["gitdir"]):
        return f"skipped: {match['gitdir']} is not canonical"
    remove_tree(match["gitdir"])
    return "done"


def _delete_remote_ref(entry: dict) -> str:
    stale, notes = _stale_sets(entry["repo"])
    fresh = {e["name"]: e for e in _remote_items(entry["repo"], stale)}
    match = fresh.get(entry["name"])
    if match is None and notes:
        return f"skipped: {'; '.join(notes)}"
    if match is None:
        return f"skipped: {entry['ref']} no longer stale on {entry['remote']}"
    if _riskier(match, entry) or match["sha"] != entry["sha"]:
        return f"skipped: changed since plan ({match['reason']})"
    _git(["update-ref", "-d", entry["ref"], entry["sha"]], entry["repo"])
    return "done"


def delete_refs(entry: dict) -> str:
    """
    Args:
        entry: a registration or remote-ref plan item, classified again
            right before and kept unless its risk stayed at or below the
            planned one and below high: a registration by removing exactly
            its `<common>/worktrees/<id>` directory while its HEAD is
            unchanged, a remote-ref while a fresh `git remote prune
            --dry-run` still lists it at the planned sha.

    Returns:
        done, or skipped with why.

    Raises:
        GitRunError: when a git call fails.
        OSError: when reading or removing the registration fails.
        ValueError: for any other kind.
    """
    if entry["kind"] == "registration":
        return _delete_registration(entry)
    if entry["kind"] == "remote-ref":
        return _delete_remote_ref(entry)
    raise ValueError(f"not a ref item: {entry['kind']}")
