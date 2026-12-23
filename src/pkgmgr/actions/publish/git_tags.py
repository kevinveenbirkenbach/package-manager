from __future__ import annotations

import os

from pkgmgr.core.git import run
from pkgmgr.core.git.queries import (
    get_tags_at_ref,
    get_upstream_remote,
    list_remotes,
)
from pkgmgr.core.version.semver import SemVer, is_semver_tag


def head_semver_tags(cwd: str = ".") -> list[str]:
    tags = get_tags_at_ref("HEAD", cwd=cwd)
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
    """
    clone = ["clone", "--quiet", "--shared", "--no-checkout", "--origin", "origin"]
    run([*clone, repo_dir, target])
    run(["checkout", "--quiet", "--detach", f"refs/tags/{tag}"], cwd=target)
    if os.path.lexists(os.path.join(target, ".gitmodules")):
        address = _server_address(repo_dir)
        if address:
            run(["remote", "set-url", "origin", address], cwd=target)
        run(["submodule", "--quiet", "update", "--init", "--recursive"], cwd=target)
