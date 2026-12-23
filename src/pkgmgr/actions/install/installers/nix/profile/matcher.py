from __future__ import annotations

import os
from typing import Any
from urllib.parse import unquote, urlsplit

from .models import NixProfileEntry

LOCAL_SCHEMES = ("git+file", "path")
FORGE_SCHEMES = ("github", "gitlab", "sourcehut")


def entry_matches_output(entry: NixProfileEntry, output: str) -> bool:
    """
    Heuristic matcher: output is typically a flake output name (e.g. "pkgmgr"),
    and we match against name/attrPath patterns.
    """
    out = (output or "").strip()
    if not out:
        return False

    candidates = [entry.name, entry.attr_path]

    for c in candidates:
        c = (c or "").strip()
        if not c:
            continue

        # Direct match
        if c == out:
            return True

        # AttrPath contains "#<output>"
        if f"#{out}" in c:
            return True

        # AttrPath ends with ".<output>"
        if c.endswith(f".{out}"):
            return True

        # Name pattern "<output>-<n>" (common, e.g. pkgmgr-1)
        if c.startswith(f"{out}-"):
            return True

        # Historical special case: repo is "package-manager" but output is "pkgmgr"
        if out == "pkgmgr" and c.startswith("package-manager-"):
            return True

    return False


def entry_from_other_flake(entry: NixProfileEntry, repo_dir: str | None) -> bool:
    """
    Args:
      entry: a profile entry.
      repo_dir: the repository being installed, if known.

    Returns:
      True when the entry records the flake it was installed from and that
      flake is not repo_dir.
    """
    if not entry.origin or not repo_dir:
        return False
    url = urlsplit(entry.origin)
    if url.scheme not in LOCAL_SCHEMES:
        return True
    return os.path.realpath(unquote(url.path)) != os.path.realpath(repo_dir)


def _account_and_name(path: str) -> list[str]:
    """
    Args:
      path: the path of a repository on a server or on this machine, such as
        owner/tool, /owner/tool.git or /repos/github.com/owner/tool.

    Returns:
      Its last two parts in lower case, ["owner", "tool"] for each of these.
    """
    parts = path.strip("/").removesuffix(".git").casefold().split("/")
    return parts[-2:]


def entry_from_same_repository(
    entry: NixProfileEntry, repo_dir: str, repo: dict[str, Any]
) -> bool:
    """
    Args:
      entry: a profile entry.
      repo_dir: the repository being installed.
      repo: its config entry.

    Returns:
      Whether the entry came from this checkout, from the same account and
      repository on a server or in another folder, or from a checkout of the same
      name that is gone, as after a move. An entry that names no flake did not.
    """
    if not entry.origin:
        return False
    if not entry_from_other_flake(entry, repo_dir):
        return True
    url = urlsplit(entry.origin)
    path = unquote(url.path)
    if url.scheme in LOCAL_SCHEMES:
        here, there = map(_account_and_name, (os.path.abspath(repo_dir), path))
        return here == there or (here[-1] == there[-1] and not os.path.exists(path))
    if url.scheme in FORGE_SCHEMES:
        path = "/".join(path.split("/")[:2])
    named = f"{repo.get('account')}/{repo.get('repository')}"
    return _account_and_name(path) == _account_and_name(named)
