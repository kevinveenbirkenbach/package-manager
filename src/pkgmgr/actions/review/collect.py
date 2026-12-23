from __future__ import annotations

import os
import tempfile

from pkgmgr.core.git.run import END_OF_OPTIONS

from .checks import (
    attribute_binary,
    cut_history,
    hidden_entries,
    unmerged_entries,
    unsafe_configs,
)
from .diff import parse_diff
from .files import read_note, untracked_views
from .model import Commit, FileView, Review, Section
from .repo import base_ref, git_optional, git_text, top_level
from .views import file_views

DIFF_FLAGS = [
    "--raw",
    "--patch",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "-M",
    "--submodule=short",
    "--ignore-submodules=none",
    "--src-prefix=a/",
    "--dst-prefix=b/",
]
NOT_COMPUTED = "(not computed, see the warnings)"
UNMERGED = "(index has unmerged entries)"


def _commit(sha: str, anchor: str, top: str, limit: int) -> Commit:
    meta = git_text(
        [
            "show",
            "-s",
            "--no-color",
            "--no-show-signature",
            "--format=%h%x00%an <%ae>%x00%s%x00%b",
            END_OF_OPTIONS,
            sha,
        ],
        top,
    )
    short, author, subject, body = meta.split("\0", 3)
    patch = git_text(
        [
            "show",
            "--format=",
            "--no-show-signature",
            "--diff-merges=first-parent",
            *DIFF_FLAGS,
            END_OF_OPTIONS,
            sha,
        ],
        top,
    )
    return Commit(
        anchor=anchor,
        short=short,
        author=author,
        subject=subject,
        body=body.rstrip("\n"),
        files=file_views(parse_diff(patch), anchor, top, limit),
    )


def _commits(
    base_sha: str | None, head: str | None, top: str, limit: int
) -> tuple[Commit, ...]:
    if base_sha is None or head is None:
        return ()
    shas = git_text(["rev-list", END_OF_OPTIONS, f"{base_sha}..{head}"], top)
    return tuple(
        _commit(sha, f"commit-{index}", top, limit)
        for index, sha in enumerate(shas.split(), 1)
    )


def _head(top: str) -> tuple[str | None, str | None]:
    """
    Args:
        top: Top level of the working tree.

    Returns:
        Full and short id of the commit HEAD names, None twice before the
        first commit.
    """
    full = git_optional(
        ["rev-parse", "--verify", "--quiet", END_OF_OPTIONS, "HEAD"], top
    )
    if full is None:
        return None, None
    return full, git_text(["rev-parse", "--short", END_OF_OPTIONS, full], top).strip()


def _empty_tree(top: str) -> str:
    return git_text(["hash-object", "-t", "tree", os.devnull], top).strip()


def _without_attributes(top: str) -> dict[str, str]:
    count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    return {
        "GIT_ATTR_SOURCE": _empty_tree(top),
        "GIT_CONFIG_COUNT": str(count + 1),
        f"GIT_CONFIG_KEY_{count}": "core.attributesFile",
        f"GIT_CONFIG_VALUE_{count}": os.devnull,
    }


def _unstaged_patch(top: str) -> str:
    return git_text(["diff", *DIFF_FLAGS], top, env=_without_attributes(top))


def _index_patch(top: str, against: str) -> str:
    """
    Args:
        top: Top level of the working tree.
        against: Full id of the commit or tree the index is compared with.

    Returns:
        The staged patch, read from the index alone: git gets an empty working
        tree, because it shows a file there in place of an entry whose size
        and times it matches.
    """
    git_dir = git_text(["rev-parse", "--absolute-git-dir"], top).strip()
    with tempfile.TemporaryDirectory() as empty:
        env = {
            **_without_attributes(top),
            "GIT_DIR": git_dir,
            "GIT_WORK_TREE": empty,
        }
        return git_text(["diff", "--cached", *DIFF_FLAGS, against, "--"], empty, env)


def _staged(
    top: str, head: str | None, skipped: str | None, unmerged: list[str]
) -> tuple[str, str]:
    """
    Args:
        top: Top level of the working tree.
        head: Full id of the commit HEAD names, None before the first commit.
        skipped: Why git must not write the index tree, or None.
        unmerged: Warnings about unmerged entries, which leave no tree.

    Returns:
        The index tree as the page names it and the staged patch, taken from
        that very tree unless there is none.
    """
    against = head or _empty_tree(top)
    if skipped or unmerged:
        return NOT_COMPUTED if skipped else UNMERGED, _index_patch(top, against)
    tree = git_text(["write-tree"], top, env=_without_attributes(top)).strip()
    return tree, git_text(["diff", *DIFF_FLAGS, against, tree, "--"], top)


def _warnings(
    top: str,
    skipped: str | None,
    found: list[str],
    tracked: list[FileView],
    unstaged: list[FileView],
) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            ([skipped] if skipped else [])
            + found
            + hidden_entries(top)
            + attribute_binary(tracked, top)
            + attribute_binary(unstaged, top, _without_attributes(top))
        )
    )


def collect_review(
    cwd: str, max_file_lines: int, base: str | None, notes: list[str]
) -> Review:
    """
    Args:
        cwd: Directory inside the git working copy to review.
        max_file_lines: Diff lines shown per file before the rest is summarised.
        base: Branch, under refs/heads/ or refs/remotes/, whose ``REF..HEAD``
            commits are listed, or None for no Commits section.
        notes: Regular text files shown verbatim at the top, relative to
            ``cwd``; a symbolic link anywhere in the path is refused.

    Returns:
        The collected Review model.
    """
    top = top_level(cwd)
    base_name, base_sha = (None, None) if base is None else base_ref(base, top)
    note_items = tuple(read_note(path, cwd) for path in notes)
    head, head_short = _head(top)
    unsafe = unsafe_configs(top)
    skipped = (
        f"Unstaged changes and index tree not computed: {'; '.join(unsafe)}."
        if unsafe
        else None
    )
    unmerged = unmerged_entries(top)
    index_tree, patch = _staged(top, head, skipped, unmerged)
    staged = Section(
        key="staged",
        title="Staged",
        files=file_views(parse_diff(patch), "staged", top, max_file_lines),
        skipped=None,
    )
    unstaged = Section(
        key="unstaged",
        title="Unstaged",
        files=()
        if skipped
        else file_views(
            parse_diff(_unstaged_patch(top)), "unstaged", top, max_file_lines
        ),
        skipped=skipped,
    )
    untracked = Section(
        key="untracked",
        title="Untracked",
        files=untracked_views(top, max_file_lines),
        skipped=None,
    )
    commits = _commits(base_sha, head, top, max_file_lines)
    cut = [] if base_sha is None else cut_history(top)
    tracked = [
        *staged.files,
        *(view for commit in commits for view in commit.files),
    ]
    return Review(
        top_level=top,
        name=os.path.basename(top),
        branch=git_optional(
            ["symbolic-ref", "--short", "-q", END_OF_OPTIONS, "HEAD"], top
        ),
        head=head_short,
        index_tree=index_tree,
        base=base_name,
        base_short=None
        if base_sha is None
        else git_text(["rev-parse", "--short", END_OF_OPTIONS, base_sha], top).strip(),
        warnings=_warnings(
            top, skipped, [*cut, *unmerged], tracked, list(unstaged.files)
        ),
        notes=note_items,
        sections=(staged, unstaged, untracked),
        commits=commits,
    )
