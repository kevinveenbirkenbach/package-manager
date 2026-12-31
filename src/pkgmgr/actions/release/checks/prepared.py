from __future__ import annotations

import os

from pkgmgr.core.version.semver import SemVer, extract_semver_from_tags
from pkgmgr.core.version.source import read_changelog_version

from ..git_ops import released_tags, tagging
from ..options import ReleaseOptions


def refuse_second_prepare(options: ReleaseOptions) -> None:
    """
    Args:
        options: a release that is only prepared.

    Raises:
        RuntimeError: the newest version of the changelog is not released, so it
            is prepared already, or it was released without a tag.
    """
    repo_root = os.path.dirname(os.path.abspath(options.changelog_path))
    newest = read_changelog_version(repo_root)
    released = [version for _, version in extract_semver_from_tags(released_tags())]
    if not newest or SemVer.parse(newest) in released:
        return
    tag = SemVer.parse(newest).to_tag()
    highest = max(released, default=SemVer.parse(newest))
    if highest > SemVer.parse(newest):
        way = (
            f"{highest.to_tag()} is out already, so it cannot be released any more: "
            "take its entry out, the text can go into the next one, stage that and "
            "repeat."
        )
    else:
        way = (
            "If it is prepared, release it with 'pkgmgr release --finish' after its "
            "merge, or take back what --prepare changed to write it anew."
        )
    raise RuntimeError(
        f"CHANGELOG.md names version {newest}, which is not released yet.\n{way}\n"
        f"If it was released without a tag, set that first: {tagging(tag)}."
    )
