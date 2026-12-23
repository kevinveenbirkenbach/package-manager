from __future__ import annotations

import os
import sys
from typing import Any

from pkgmgr.actions.changelog import generate_changelog
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail_without_selection
from pkgmgr.cli.selection import lacks_named_checkout
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.git.queries import get_tags
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.text import visible
from pkgmgr.core.version.semver import extract_semver_from_tags

Repository = dict[str, Any]


def _find_previous_and_current_tag(
    tags: list[str],
    target_tag: str | None = None,
) -> tuple[str | None, str | None]:
    """
    Given a list of tags and an optional target tag, determine
    (previous_tag, current_tag) on the SemVer axis.

    If target_tag is None:
        - If there are at least two SemVer tags, return (prev, latest).
        - If there is only one SemVer tag, return (None, latest).
        - If there are no SemVer tags, return (None, None).

    If target_tag is given:
        - If target_tag is not a SemVer tag or is unknown, return (None, None).
        - Otherwise, return (previous_semver_tag, target_tag).
          If there is no previous SemVer tag, previous_semver_tag is None.
    """
    semver_pairs = extract_semver_from_tags(tags)
    if not semver_pairs:
        return None, None

    # Sort ascending by SemVer
    semver_pairs.sort(key=lambda item: item[1])

    tag_to_index = {tag: idx for idx, (tag, _ver) in enumerate(semver_pairs)}

    if target_tag is None:
        if len(semver_pairs) == 1:
            return None, semver_pairs[0][0]
        prev_tag = semver_pairs[-2][0]
        latest_tag = semver_pairs[-1][0]
        return prev_tag, latest_tag

    # target_tag is specified
    if target_tag not in tag_to_index:
        return None, None

    idx = tag_to_index[target_tag]
    current_tag = semver_pairs[idx][0]
    if idx == 0:
        return None, current_tag

    previous_tag = semver_pairs[idx - 1][0]
    return previous_tag, current_tag


def _refs(tags: list[str], range_arg: str) -> tuple[str | None, str | None]:
    """
    Args:
        tags: the tags of the repository.
        range_arg: ``A..B``, a version tag, or empty for the last two of them.

    Returns:
        The refs the changelog runs from and to; None stands for the first commit
        and for HEAD, both of them for the whole history.
    """
    if ".." in range_arg:
        from_ref, _, to_ref = range_arg.partition("..")
        return from_ref or None, to_ref or None
    refs = _find_previous_and_current_tag(tags, target_tag=range_arg or None)
    if range_arg and refs[1] is None:
        print(f"[WARN] Tag {range_arg!r} not found or not a SemVer tag.")
        print("[INFO] Falling back to full history.")
    return refs


def _print_changelog(repo_dir: str, range_arg: str) -> bool:
    """
    Args:
        repo_dir: the directory of the repository.
        range_arg: the range as _refs takes it.

    Returns:
        Whether git could read its tags.
    """
    try:
        tags = get_tags(cwd=repo_dir)
    except (GitBaseError, OSError) as exc:
        print(f"[ERROR] Could not read git tags: {exc}")
        return False
    from_ref, to_ref = _refs(tags, range_arg)
    text = generate_changelog(
        cwd=repo_dir, from_ref=from_ref, to_ref=to_ref, include_merges=False
    )
    if from_ref or to_ref:
        print(f"Range: {from_ref or '<root>'}..{to_ref or 'HEAD'}")
    else:
        print("Range: <full history>")
    print("", *map(visible, text.split("\n")), "", sep="\n")
    return True


def _report_repository(repo: Repository, ctx: CLIContext, range_arg: str) -> bool:
    """
    Args:
        repo: the config entry of the repository.
        ctx: the CLI context.
        range_arg: the range as _refs takes it.

    Returns:
        Whether nothing about it failed; one that is not cloned is no failure.
    """
    try:
        repo_dir = resolve_repo_dir(ctx.repositories_base_dir, repo)
    except (AttributeError, KeyError, TypeError):
        repo_dir = None
    print(f"\nRepository: {get_repo_identifier(repo, ctx.all_repositories)}")
    if not repo_dir or not os.path.isdir(repo_dir):
        print("----------------------------------------")
        print(
            "[INFO] Skipped: repository directory does not exist "
            "locally, changelog generation is not possible."
        )
        return True
    print(f"Path:       {repo_dir}")
    print("----------------------------------------")
    return _print_changelog(repo_dir, range_arg)


def handle_changelog(
    args,
    ctx: CLIContext,
    selected: list[Repository],
) -> None:
    """
    Args:
        args: the parsed ``pkgmgr changelog`` arguments with ``range``:
            empty for the last two version tags, a version tag for the
            commits since the version tag before it, or ``A..B``.
        ctx: the CLI context.
        selected: the repositories whose commits are printed.

    Raises:
        SystemExit: with code 1 when no repository is selected, or at the end
            when the tags of one could not be read.
    """
    if not selected:
        fail_without_selection("changelog", args)

    range_arg: str = getattr(args, "range", "") or ""

    print("pkgmgr changelog")
    print("=================")

    failed = [r for r in selected if not _report_repository(r, ctx, range_arg)]
    if failed or lacks_named_checkout(args, ctx, selected):
        sys.exit(1)
