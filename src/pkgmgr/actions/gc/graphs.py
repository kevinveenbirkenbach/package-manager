from __future__ import annotations

import os
import sqlite3
import stat
from dataclasses import dataclass
from urllib.parse import quote

CACHE_NAME = "codebase-memory-mcp"
IGNORED = ("_config.db", "activity.db")
SIDECARS = ("", "-wal", "-shm")


@dataclass(frozen=True)
class Graph:
    """
    Args:
        path: the project's `.db` file in the cache directory.
        root: the root path recorded in its `projects` table; None when
            it could not be read.
        size_bytes: allocated bytes of the db and its -wal and -shm files.
        problem: why the root could not be read; None when it was.
    """

    path: str
    root: str | None
    size_bytes: int
    problem: str | None


def cache_dir() -> str:
    """
    Returns:
        CBM_CACHE_DIR when set, else codebase-memory-mcp under
        XDG_CACHE_HOME or ~/.cache.
    """
    explicit = os.environ.get("CBM_CACHE_DIR")
    if explicit:
        return explicit
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, CACHE_NAME)


def _files(path: str) -> list[str]:
    return [path + suffix for suffix in SIDECARS if os.path.lexists(path + suffix)]


def _size(path: str) -> int:
    total = 0
    for name in _files(path):
        try:
            total += os.lstat(name).st_blocks * 512
        except OSError:
            continue
    return total


def _project_db(name: str, path: str) -> bool:
    if not name.endswith(".db") or name in IGNORED or name.startswith("."):
        return False
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def _uri(path: str) -> str:
    if os.path.lexists(path + "-wal"):
        return f"file:{quote(path)}?mode=ro"
    return f"file:{quote(path)}?mode=ro&immutable=1"


def _root(path: str) -> tuple[str | None, str | None]:
    try:
        con = sqlite3.connect(_uri(path), uri=True)
        try:
            rows = con.execute("SELECT root_path FROM projects").fetchall()
        finally:
            con.close()
    except sqlite3.Error as exc:
        return None, f"unreadable: {exc}"
    if len(rows) != 1:
        return None, f"expected one project, found {len(rows)}"
    root = rows[0][0]
    if not isinstance(root, str) or not os.path.isabs(root):
        return None, "root path is not absolute"
    return root, None


def read_graph(path: str) -> Graph | None:
    """
    Args:
        path: a file in the cache directory.

    Returns:
        Its Graph, or None when it is no project db (any more).
    """
    if not _project_db(os.path.basename(path), path):
        return None
    root, problem = _root(path)
    return Graph(path, root, _size(path), problem)


def graphs() -> list[Graph]:
    """
    Returns:
        One Graph per project db in cache_dir(), by file name; empty when
        the directory does not exist.

    Raises:
        OSError: when the directory exists but cannot be listed.
    """
    base = cache_dir()
    try:
        names = sorted(os.listdir(base))
    except FileNotFoundError:
        return []
    found = [read_graph(os.path.join(base, name)) for name in names]
    return [graph for graph in found if graph is not None]


def remove_graph(path: str) -> None:
    """
    Args:
        path: a project db; it and its -wal and -shm files are deleted.

    Raises:
        OSError: when a file cannot be deleted.
    """
    for name in _files(path):
        os.unlink(name)


def _unlink(path: str, root: str) -> str:
    if os.path.lexists(root):
        return f"graph kept: {path}: root exists again"
    try:
        remove_graph(path)
    except OSError as exc:
        return f"graph kept: {path}: {exc.strerror or exc}"
    return f"graph removed: {path}"


def drop_graphs(root: str) -> list[str]:
    """
    Args:
        root: a checkout that was just removed; while it still exists
            nothing is deleted.

    Returns:
        One note per graph recorded for root: removed, or kept with the
        reason. A db whose root cannot be read is never deleted.
    """
    if os.path.lexists(root):
        return []
    target = os.path.realpath(root)
    try:
        found = graphs()
    except OSError as exc:
        return [f"graphs not checked: {exc.strerror or exc}"]
    return [
        _unlink(graph.path, root)
        for graph in found
        if graph.root is not None and os.path.realpath(graph.root) == target
    ]
