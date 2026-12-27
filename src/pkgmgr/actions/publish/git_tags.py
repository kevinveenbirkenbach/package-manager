from __future__ import annotations

import os

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.queries import (
    get_tags_at_ref,
    get_upstream_remote,
    list_remotes,
)
from pkgmgr.core.text import visible
from pkgmgr.core.version.semver import SemVer, is_semver_tag

from .types import PublishError


def head_semver_tags(cwd: str = ".") -> list[str]:
    """
    Args:
        cwd: the repository to read.

    Returns:
        The version tags on HEAD, the highest one last.

    Raises:
        GitRunError: git could not read them, or one has a name that is no UTF-8.
    """
    try:
        tags = get_tags_at_ref("HEAD", cwd=cwd)
    except UnicodeDecodeError as exc:
        raise GitRunError(
            "A tag on HEAD has a name that is no UTF-8, so its versions cannot be "
            "read. Give that tag another name."
        ) from exc
    tags = [t for t in tags if is_semver_tag(t) and t.startswith("v")]
    return sorted(tags, key=SemVer.parse)


def _server_address(repo_dir: str) -> str | None:
    """
    Args:
        repo_dir: absolute path of a repository.

    Returns:
        The address its relative submodule addresses start from: the one of origin,
        else of the remote its branch follows, else of any other; None without one.
    """
    remotes = list_remotes(repo_dir)
    wanted = ("origin", get_upstream_remote(cwd=repo_dir), *remotes)
    known = [name for name in wanted if name in remotes]
    return run(["remote", "get-url", known[0]], cwd=repo_dir) if known else None


def _refuse_links_out(folder: str) -> None:
    """
    Args:
        folder: a fresh copy of a repository.

    Raises:
        PublishError: a symbolic link in it leads to a file outside of it, which the
            build would put into the package.
    """
    root = os.path.realpath(folder)
    paths = (
        os.path.join(place, name)
        for place, folders, files in os.walk(root)
        for name in (*folders, *files)
    )
    outside = [
        visible(os.path.relpath(path, root))
        for path in paths
        if os.path.islink(path)
        and os.path.exists(path)
        and os.path.commonpath([root, os.path.realpath(path)]) != root
    ]
    if outside:
        raise PublishError(
            "A symbolic link leads out of the repository, so the package could hold "
            f"what is there: {', '.join(outside)}. Put the file itself in its place, "
            "then release the next version."
        )


def tagged_checkout(repo_dir: str, tag: str, target: str) -> None:
    """
    Args:
        repo_dir: absolute path of a repository.
        tag: one of its tags.
        target: the folder to create, a clone of the repository that holds the
            files of the tagged commit with its submodules and nothing else. It
            borrows the objects of the repository, so it is for a short time.

    Raises:
        GitRunError: The repository could not be cloned, or the commit or a
            submodule could not be checked out.
        PublishError: As _refuse_links_out raises it.
    """
    clone = ["clone", "--quiet", "--shared", "--no-checkout", "--origin", "origin"]
    run([*clone, repo_dir, target])
    run(["checkout", "--quiet", "--detach", f"refs/tags/{tag}"], cwd=target)
    if os.path.lexists(os.path.join(target, ".gitmodules")):
        address = _server_address(repo_dir)
        if address:
            run(["remote", "set-url", "origin", address], cwd=target)
        run(["submodule", "--quiet", "update", "--init", "--recursive"], cwd=target)
    _refuse_links_out(target)
