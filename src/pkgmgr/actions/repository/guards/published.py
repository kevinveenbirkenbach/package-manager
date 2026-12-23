from __future__ import annotations

from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass

from pkgmgr.actions.repository._trusted import (
    HEADS,
    TAGS,
    PushRefusedError,
    Target,
    fetch_heads,
    fetch_refs,
    list_refs,
    tgit,
    tgit_bytes,
    try_git,
)
from pkgmgr.core.git import GitRunError
from pkgmgr.core.git.queries import get_config_values
from pkgmgr.core.git.urls import url_allowed

# Exception: color.ui=always or diff.submodule=log would leave patch-id nothing to read
_PATCHES = (
    "log",
    "--no-walk",
    "--stdin",
    "--remerge-diff",
    "--root",
    "--full-index",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--submodule=short",
    "--ignore-submodules=none",
    "--format=commit %H",
)


@dataclass(frozen=True)
class _Commit:
    mark: str
    sha: str
    tree: str
    parents: int


def _upstream_branch(target: Target) -> tuple[str, str] | None:
    remote = try_git(
        target.repo_dir, "config", "--get", f"branch.{target.branch}.remote"
    )
    merge = try_git(target.repo_dir, "config", "--get", f"branch.{target.branch}.merge")
    if not remote or remote == "." or not (merge or "").startswith("refs/heads/"):
        return None
    return remote, merge[len("refs/heads/") :]


def _upstream_tip(target: Target) -> tuple[str | None, str | None]:
    upstream = _upstream_branch(target)
    if upstream is None:
        return None, None
    remote, name = upstream
    if remote == target.remote:
        return name, None
    urls = get_config_values(f"remote.{remote}.url", cwd=target.repo_dir)
    if not urls or not url_allowed(urls[0]):
        return None, None
    try:
        return None, fetch_heads(target, urls[0], [name], "refs/pkgmgr/upstream").get(
            name
        )
    except GitRunError:
        return None, None


def _holding_head(target: Target, prefix: str) -> list[str]:
    refs = try_git(
        target.repo_dir,
        "for-each-ref",
        f"--contains={target.head}",
        "--format=%(refname)",
        prefix,
    )
    return [ref[len(prefix) :] for ref in (refs or "").splitlines()]


def _said_to_hold_head(target: Target, listed: dict[str, str]) -> list[str]:
    """
    Args:
      target: the checkout and its temporary repository.
      listed: the push remote's branches and tags.

    Returns:
      At most one of them that holds HEAD by the checkout's tracking refs and
      tags. An agent may have written those, so they only name a ref to fetch.

    """
    branches = _holding_head(target, f"refs/remotes/{target.remote}/")
    refs = [f"{HEADS}{name}" for name in branches]
    refs += [f"{TAGS}{name}" for name in _holding_head(target, TAGS)]
    return [ref for ref in refs if ref in listed][:1]


def held_elsewhere(target: Target) -> list[str]:
    """
    Args:
      target: the checkout and its temporary repository.

    Returns:
      The branches of other remotes than the push remote, as `remote/branch`,
      that hold HEAD by the checkout's tracking refs.

    """
    names = _holding_head(target, "refs/remotes/")
    return [name for name in names if not name.startswith(f"{target.remote}/")]


def _held(target: Target, commits: Iterable[str]) -> list[str]:
    found = tgit_bytes(
        target.tdir,
        "cat-file",
        "--batch-check=%(objectname) %(objecttype)",
        stdin="\n".join(commits).encode(),
    )
    named = (line.split() for line in found.decode().splitlines())
    return [name for name, kind in named if kind == "commit"]


def bases(target: Target) -> tuple[str | None, list[str]]:
    """
    Args:
      target: the copied checkout.

    Returns:
      The push remote's tip of the branch, and the published commits the
      temporary repository holds: the tips of the branch, of its upstream, of
      main and master, and of every other branch or tag HEAD descends from or
      that is known to hold HEAD.

    """
    upstream_name, upstream_sha = _upstream_tip(target)
    listed = list_refs(target, target.fetch_url, "--heads", "--tags")
    branches = filter(None, (target.branch, upstream_name, "main", "master"))
    tips = fetch_refs(
        target,
        target.fetch_url,
        [*(f"{HEADS}{name}" for name in branches), *_said_to_hold_head(target, listed)],
        "refs/pkgmgr/base",
        listed,
    )
    published = {*tips.values(), *_held(target, listed.values())}
    if upstream_sha:
        published.add(upstream_sha)
    return tips.get(target.branch_ref), sorted(published)


def unpushed_signatures(target: Target, published: list[str]) -> dict[str, str]:
    """
    Args:
      target: the copied checkout.
      published: the commits `bases` returns.

    Returns:
      The `%G?` signature status of every commit of HEAD that none of them
      reaches; HEAD is missing when it is published itself.

    Raises:
      PushRefusedError: nothing published shares history with HEAD.

    """
    related = ""
    if published:
        with suppress(GitRunError):
            related = tgit(target.tdir, "merge-base", target.head, *published)
    if not related:
        raise PushRefusedError(
            f"{target.repo_dir}: no {target.remote}/{target.branch}, no upstream "
            f"and no {target.remote}/main or {target.remote}/master to sign against"
        )
    lines = tgit(
        target.tdir, "log", "--format=%H %G?", target.head, "--not", *published
    ).splitlines()
    return dict(line.split() for line in lines)


def _patch_ids(target: Target, commits: list[str]) -> dict[str, str]:
    """
    Args:
      target: the checkout and its temporary repository.
      commits: the commits to number.

    Returns:
      The patch id of each, whitespace counted, and for a merge that of its
      difference to the merge git makes by itself; "" for a commit without
      changes and for a merge without such a difference.

    """
    ids = dict.fromkeys(commits, "")
    if ids:
        patches = tgit_bytes(target.tdir, *_PATCHES, stdin="\n".join(ids).encode())
        numbered = tgit_bytes(target.tdir, "patch-id", "--verbatim", stdin=patches)
        for line in numbered.decode().splitlines():
            number, commit = line.split()
            ids[commit] = number
    return ids


def _lost_singles(
    target: Target, ours: list[_Commit], theirs: list[_Commit]
) -> set[str]:
    """
    Args:
      target: the checkout and its temporary repository.
      ours: the commits only the new side has.
      theirs: the commits only the old tip has.

    Returns:
      Those of `theirs` with at most one parent that have no equal change in
      `ours`. git's mark ignores whitespace, so marked ones are compared again.

    """
    marked = [c.sha for c in (*ours, *theirs) if c.mark == "="]
    ids = _patch_ids(target, marked)
    kept = {ids[c.sha] for c in ours if c.sha in ids}
    return {c.sha for c in theirs if c.parents < 2 and ids.get(c.sha) not in kept}


def _lost_merges(target: Target, trees: set[str], theirs: list[_Commit]) -> set[str]:
    """
    Args:
      target: the checkout and its temporary repository.
      trees: the trees of the new side's commits.
      theirs: the commits only the old tip has.

    Returns:
      The merges of `theirs` with work of their own, such as a conflict solved
      by hand, and those of more than two, which git cannot repeat to compare.
      One whose tree the new side has is no loss: that is a merge signed again.

    """
    merges = [c for c in theirs if c.parents > 1 and c.tree not in trees]
    own = _patch_ids(target, [c.sha for c in merges if c.parents == 2])
    return {c.sha for c in merges if own.get(c.sha) != ""}


def lost_commits(target: Target, tip: str, old: str) -> set[str]:
    """
    Args:
      target: the checkout and its temporary repository, which holds both tips.
      tip: the commit that stays or comes.
      old: the tip a push would replace.

    Returns:
      The commits of `old` whose work `tip` lacks.

    """
    gone = set(tgit(target.tdir, "rev-list", old, f"^{tip}").split())
    if not gone:
        return gone
    ours: list[_Commit] = []
    theirs: list[_Commit] = []
    listed = tgit(
        target.tdir, "log", "--cherry-mark", "--format=%m %H %T %P", f"{tip}...{old}"
    )
    for line in listed.splitlines():
        mark, sha, tree, *parents = line.split()
        side = theirs if sha in gone else ours
        side.append(_Commit(mark, sha, tree, len(parents)))
    trees = {c.tree for c in ours}
    return _lost_singles(target, ours, theirs) | _lost_merges(target, trees, theirs)
