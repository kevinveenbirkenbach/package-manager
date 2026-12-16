from __future__ import annotations

import os
import sqlite3

PROJECTS = (
    "CREATE TABLE projects (name TEXT PRIMARY KEY, indexed_at TEXT NOT NULL, "
    "root_path TEXT NOT NULL)"
)


def write_graph(cache: str, name: str, root: str) -> str:
    """
    Args:
        cache: the CBM_CACHE_DIR of the test.
        name: the db file name without `.db`.
        root: the root path its projects table records.

    Returns:
        The path of the written db.
    """
    os.makedirs(cache, exist_ok=True)
    path = os.path.join(cache, f"{name}.db")
    con = sqlite3.connect(path)
    try:
        with con:
            con.execute(PROJECTS)
            con.execute("INSERT INTO projects VALUES (?, ?, ?)", (name, "now", root))
    finally:
        con.close()
    return path
