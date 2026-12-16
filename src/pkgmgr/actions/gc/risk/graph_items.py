from __future__ import annotations

import os
import stat

from pkgmgr.actions.branch.gc import _describe
from pkgmgr.actions.gc.graphs import Graph, cache_dir, graphs, read_graph, remove_graph
from pkgmgr.core.git.errors import GitBaseError, GitNotRepositoryError
from pkgmgr.core.git.run import run, strict_env

from .levels import LOW, MEDIUM, item

NO_REPO = "root is no git repository"


def _orphaned(root: str) -> tuple[str, str] | None:
    try:
        mode = os.stat(root).st_mode
    except (FileNotFoundError, NotADirectoryError):
        return LOW, "root missing"
    except OSError as exc:
        return MEDIUM, f"root not checkable: {_describe(exc)}"
    if not stat.S_ISDIR(mode):
        return LOW, NO_REPO
    try:
        with strict_env():
            run(["rev-parse", "--git-dir"], cwd=root, scan=True)
    except GitNotRepositoryError:
        if os.path.lexists(os.path.join(root, ".git")):
            return MEDIUM, "git metadata not readable"
        return LOW, NO_REPO
    except (GitBaseError, OSError) as exc:
        return MEDIUM, f"git check failed: {_describe(exc)}"
    return None


def _verdict(graph: Graph) -> tuple[str, str] | None:
    if graph.problem is not None:
        return MEDIUM, graph.problem
    if graph.root is None:
        raise ValueError(f"{graph.path}: neither a root nor a problem")
    return _orphaned(graph.root)


def graph_items() -> tuple[list[dict], list[str]]:
    """
    Returns:
        The items and the warnings. One item of kind graph per
        codebase-memory-mcp project db whose root is missing or no git
        repository (low), or whose root could not be read or checked
        (medium); a graph of a live git root is not listed. Each item
        names the db and adds root and size_bytes.
    """
    try:
        found = graphs()
    except OSError as exc:
        return [], [f"{cache_dir()}: code graphs not listed: {_describe(exc)}"]
    items = []
    for graph in found:
        verdict = _verdict(graph)
        if verdict:
            risk, reason = verdict
            items.append(
                item(
                    "graph",
                    graph.path,
                    risk,
                    reason,
                    size_bytes=graph.size_bytes,
                    root=graph.root,
                )
            )
    return items, []


def delete_graph(entry: dict) -> str:
    """
    Args:
        entry: a low graph item of the plan, deleted only while its db
            still records the same root and that root is still missing or
            no git repository.

    Returns:
        done, or skipped with the reason.

    Raises:
        OSError: when the db or one of its -wal and -shm files cannot be
            deleted.
    """
    graph = read_graph(entry["name"])
    if graph is None:
        return "skipped: no longer a project db"
    if graph.root != entry["root"]:
        return "skipped: changed since plan (root differs)"
    verdict = _verdict(graph)
    if verdict is None:
        return "skipped: changed since plan (root is a git repository)"
    if verdict[0] != LOW:
        return f"skipped: changed since plan ({verdict[1]})"
    remove_graph(graph.path)
    return "done"
