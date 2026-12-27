from __future__ import annotations

import os
from pathlib import Path

from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.git.run import run
from pkgmgr.core.text import visible

INDEX = "README.md"


def _top_level() -> str:
    try:
        return os.path.realpath(run(["rev-parse", "--show-toplevel"], scan=True))
    except GitBaseError as exc:
        raise RuntimeError(
            f"{visible(os.getcwd())} is in no git repository that can be read, so "
            "nothing was changed. Change into the repository whose files you want to "
            "archive."
        ) from exc


def _links_below(top: str, path: Path) -> list[Path]:
    """
    Args:
        top: realpath of the repository's top level.
        path: absolute path whose links are not followed yet.

    Returns:
        The symbolic links on the way from top down to path, path included.

    Raises:
        RuntimeError: path does not lie at or below top.
    """
    way = [*reversed(path.parents), path]
    start = next((i for i, p in enumerate(way) if os.path.realpath(p) == top), None)
    if start is None:
        raise RuntimeError(
            f"{path} lies outside the repository {top}, so nothing was changed. "
            "Change into the repository that holds it and try again."
        )
    return [part for part in way[start + 1 :] if part.is_symlink()]


def archive_paths(directory: str, readme: str | None) -> tuple[Path, Path]:
    """
    Args:
        directory: the directory to archive, as the user gave it.
        readme: the index file the user named; None for README.md in directory.

    Returns:
        The real paths of both. Only a readme the user named may be a symbolic
        link or lie outside the repository of the current directory.

    Raises:
        RuntimeError: archiving would write or delete through a symbolic link
            or outside that repository, or there is no such repository.
    """
    path = Path(os.path.abspath(directory))
    links = _links_below(_top_level(), path)
    if links:
        raise RuntimeError(
            f"{links[0]} is a symbolic link, so nothing was changed: archive deletes "
            "no files through a link. Name the real directory instead."
        )
    real = path.resolve()
    if readme:
        return real, Path(readme).resolve()
    if (path / INDEX).is_symlink():
        raise RuntimeError(
            f"{path / INDEX} is a symbolic link, so nothing was changed: archive "
            "writes through a link only when you name it with --readme."
        )
    return real, real / INDEX
