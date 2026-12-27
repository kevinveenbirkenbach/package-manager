from __future__ import annotations

import os
import shlex

from pkgmgr.actions.publish.git_tags import head_semver_tags
from pkgmgr.actions.repository._trusted import push_remote, refuse_unsafe_config
from pkgmgr.core.git import run
from pkgmgr.core.text import visible
from pkgmgr.core.version.semver import SemVer, find_latest_version

from ..closing import (
    Released,
    preview_closing,
    refuse_closed_target,
    released_branch,
)
from ..git_ops import ensure_tree, git_here, here, own_tags
from ..options import ReleaseOptions
from .send import push_release
from .servers import ask
from .way_on import by_hand


def _unsent(remote: str) -> str:
    """
    Returns:
        The newest version tag on an earlier commit of the branch itself when the
        servers have none of that name, else empty.
    """
    newest = find_latest_version(tag for tag in own_tags() if tag.startswith("v"))
    if newest is None:
        return ""
    try:
        answers = ask(newest[0], remote)
    except RuntimeError:
        return ""
    known = answers.is_anywhere() or answers.taken or not answers.missing
    return "" if known else newest[0]


def _refuse_untagged(branch: str, options: ReleaseOptions) -> None:
    """
    Raises:
        RuntimeError: always; the text names the command that sends the version
            before the last commit, when there is one that no server has.
    """
    said = "No version tag on HEAD, so there is nothing to retry."
    remote = push_remote(".", branch)
    tag = _unsent(remote)
    if not tag:
        raise RuntimeError(
            f"{said} Run 'pkgmgr release <type>' in {here()} to create a release."
        )
    made = run(["log", "-1", "--no-show-signature", "--format=%h by %an", tag, "--"])
    refs = shlex.join([remote, f"refs/heads/{branch}", f"refs/tags/{tag}"])
    raise RuntimeError(
        f"{said} But {tag} is on a commit before it, {visible(made)}, and it was never "
        "sent. This sends it with all commits of the branch, and nobody checks their "
        "signatures then:\n"
        f"  {git_here()} push --atomic {refs}"
        f"{by_hand(tag, options)}"
    )


def retry_release(options: ReleaseOptions) -> Released:
    """
    Args:
        options: the pyproject.toml of the repository, whether this is a preview,
            the tree HEAD must have, and what is to follow. The version is the one HEAD
            is tagged with; no file is written and no version tag is set.

    Returns:
        That version, and the branch it went out with.

    Raises:
        RuntimeError: HEAD has no version tag or another tree, or the branch cannot
            be closed as asked, and nothing was pushed; or a server refused the
            push.
    """
    branch = released_branch()
    print(f"Retrying release push on branch: {branch}")
    refuse_unsafe_config(".")
    refuse_closed_target(
        branch, options, "Leave --close out and bring the branch there that way."
    )

    tags = head_semver_tags(
        cwd=os.path.dirname(os.path.abspath(options.pyproject_path))
    )
    if not tags:
        _refuse_untagged(branch, options)
    ensure_tree("HEAD", options.expect_tree)
    tag = max(tags, key=SemVer.parse)
    print(f"Re-pushing existing tag: {tag}")

    released = Released(tag, branch)
    push_release(released, options, None)

    if options.preview:
        print(f"[PREVIEW] Retry push for {tag} would now complete.")
        preview_closing(branch, options)
    else:
        print(f"Retry push completed for {tag}.")
    return released
