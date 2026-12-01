from __future__ import annotations

import json
import os
import re
import stat

from pkgmgr.actions.branch.gc import _busy
from pkgmgr.actions.branch.nofollow import canonical, remove_tree
from pkgmgr.actions.gc.report.walk import TreeStats, walk

from .levels import HIGH, LOW, MEDIUM, TMP_AGE_S, item

ENDED = ("done", "stopped")
MOUNTINFO = "/proc/self/mountinfo"
OCTAL = re.compile(r"\\([0-7]{3})")


def read_owners(path: str | None) -> dict[str, str]:
    """
    Args:
        path: a JSON object of absolute path -> task status, or None.

    Returns:
        Normalised absolute path -> lower-case status; empty without a file.

    Raises:
        OSError: when the file cannot be read.
        ValueError: when it is not such a JSON object.
    """
    if not path:
        return {}
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in data.items()
    ):
        raise ValueError(f"{path}: expected a JSON object of path -> status")
    return {os.path.abspath(k): v.lower() for k, v in data.items()}


def _measure(path: str, st: os.stat_result) -> tuple[TreeStats | None, int, float]:
    if not stat.S_ISDIR(st.st_mode):
        return None, st.st_blocks * 512, st.st_mtime
    stats = walk(path)
    return stats, stats.size_bytes, max(stats.newest_mtime, st.st_mtime)


def _mount_hold(path: str) -> tuple[str, str] | None:
    try:
        with open(MOUNTINFO, encoding="utf-8", errors="surrogateescape") as fh:
            points = [OCTAL.sub(_char, line.split()[4]) for line in fh]
    except (OSError, IndexError):
        return MEDIUM, "mount table unreadable"
    if any(p == path or p.startswith(path + os.sep) for p in points):
        return MEDIUM, "is or holds a mount point"
    return None


def _char(match: re.Match) -> str:
    return chr(int(match.group(1), 8))


def _contents(path: str, stats: TreeStats, cwds: dict) -> tuple[str, str] | None:
    if stats.foreign_entries or stats.unreadable:
        return MEDIUM, "holds foreign or unreadable entries"
    busy = _busy(cwds, path)
    return (MEDIUM, busy) if busy else None


def _held(
    path: str, stats: TreeStats | None, status: str | None, cwds: dict
) -> tuple[str, str] | None:
    if stats is not None and os.path.lexists(os.path.join(path, ".git")):
        return HIGH, "holds a git checkout: remove it as a worktree"
    if status is not None and status not in ENDED:
        return HIGH, f"owner task is {status}"
    mounted = _mount_hold(path)
    if mounted:
        return mounted
    return _contents(path, stats, cwds) if stats is not None else None


def _settled(status: str | None, age: float) -> tuple[str, str]:
    if age <= TMP_AGE_S:
        return MEDIUM, "changed within 24 h"
    if status is None:
        return MEDIUM, "no owner task known"
    return LOW, f"owner task {status}, unchanged for 24 h"


def _verdict(
    path: str, st: os.stat_result, owners: dict[str, str], now: float, cwds: dict
) -> tuple[str, str, int, float]:
    stats, size, newest = _measure(path, st)
    status = owners.get(path)
    risk, reason = _held(path, stats, status, cwds) or _settled(status, now - newest)
    return risk, reason, size, newest


def tmp_items(
    root: str, owners: dict[str, str], now: float, cwds: dict[int, str]
) -> list[dict]:
    """
    Args:
        root: the scratch directory, /tmp on a host; only its direct
            children the current user owns are listed.
        owners: absolute path -> task status from read_owners.
        now: epoch seconds the 24 h age is measured against.
        cwds: pid -> working directory of the host's processes.

    Returns:
        One item per regular file or directory, never a symlink, socket or
        foreign entry: low only when its owner task is done or stopped and
        nothing in it changed for 24 h.
    """
    items = []
    base = os.path.realpath(root)
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    for name in names:
        path = os.path.join(base, name)
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if st.st_uid != os.getuid() or not (
            stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)
        ):
            continue
        risk, reason, size, newest = _verdict(path, st, owners, now, cwds)
        items.append(
            item(
                "tmp",
                path,
                risk,
                reason,
                size_bytes=size,
                newest_mtime=newest,
                owner_status=owners.get(path),
            )
        )
    return items


def delete_tmp(
    entry: dict, owners: dict[str, str], now: float, cwds: dict[int, str]
) -> str:
    """
    Args:
        entry: a low tmp item of the plan, deleted only while still low.
        owners: as tmp_items takes them.
        now: as tmp_items takes it.
        cwds: as tmp_items takes them, read again before the delete.

    Returns:
        The result: done, or skipped with the reason.

    Raises:
        OSError: when the delete fails.
    """
    path = entry["name"]
    if not canonical(path):
        return "skipped: path is not canonical"
    st = os.lstat(path)
    if st.st_uid != os.getuid():
        return "skipped: no longer owned by this user"
    risk, reason, _, _ = _verdict(path, st, owners, now, cwds)
    if risk != LOW:
        return f"skipped: changed since plan ({reason})"
    if stat.S_ISDIR(st.st_mode):
        remove_tree(path)
    elif stat.S_ISREG(st.st_mode):
        os.unlink(path)
    else:
        return "skipped: no longer a file or directory"
    return "done"
