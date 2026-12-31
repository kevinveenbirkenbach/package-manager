from __future__ import annotations

import os

from pkgmgr.actions.repository._trusted import try_git
from pkgmgr.core.git import run
from pkgmgr.core.text import visible
from pkgmgr.core.version.semver import SemVer, is_semver_tag

from .entries import FOLDER, ChangelogArchiveError, archived, version_in
from .form import ChangelogFormError, form_findings, refusal_of
from .older import KEPT, folder_beside, older_releases


def _listed(*listing: str) -> list[str]:
    command, *rest = listing
    return [*filter(None, run([command, "-z", *rest]).split("\0"))]


def _refuse_link(folder: str) -> None:
    """
    Raises:
        ChangelogArchiveError: the folder lies behind a symbolic link, so the list in
            the changelog would lead nowhere on the server.
    """
    if os.path.realpath(folder) != os.path.abspath(folder):
        raise ChangelogArchiveError(
            f"A symbolic link leads to {visible(folder)}. Put the folder itself there, "
            "because CHANGELOG.md links to its files."
        )


def _refuse_unknown(folder: str) -> None:
    """
    Raises:
        ChangelogArchiveError: git knows other releases in the folder than lie there,
            so the list in the changelog would not fit the release commit.
    """
    tracked = map(os.path.split, _listed("ls-files", "--", folder))
    known = {name for place, name in tracked if os.path.relpath(place, folder) == "."}
    there = {*archived(os.listdir(folder))}
    faults = {
        "git does not know": there - known,
        "git has, but which are deleted here": {*archived(known)} - there,
    }
    for fault, names in faults.items():
        if names:
            raise ChangelogArchiveError(
                f"{visible(folder)} holds releases that {fault}: "
                f"{', '.join(map(visible, archived(names)))}. Stage that or take it "
                "back, because the release lists every file there."
            )


def archive_files(changelog_path: str) -> list[str]:
    """
    Args:
        changelog_path: the changelog that gets the next release.

    Returns:
        The files that its oldest releases move into then; none in a repository
        without a folder for them.

    Raises:
        ChangelogArchiveError: a release would get lost there or stand there twice.
    """
    folder = folder_beside(changelog_path)
    if folder is None:
        return []
    _refuse_link(folder)
    _refuse_unknown(folder)
    try:
        with open(changelog_path, encoding="utf-8") as f:
            changelog = f.read()
    except (OSError, UnicodeDecodeError):
        return []
    older = older_releases(folder, changelog, KEPT - 1)
    files = [os.path.join(folder, entry.file_name()) for entry in older]
    ignored = try_git(".", "check-ignore", "--", *files) if files else ""
    if ignored:
        raise ChangelogArchiveError(
            "Older releases move into these files, and .gitignore keeps them out of "
            f"the release commit:\n{ignored}\nTake that rule out."
        )
    return files


def with_older(older: list[str], files: list[str]) -> list[str]:
    """
    Args:
        older: what archive_files returned.
        files: the files that get into the release commit.

    Returns:
        These files.

    Raises:
        ChangelogArchiveError: a file with an older release is not among them, so the
            commit would lose that release.
    """
    missing = {os.path.relpath(os.path.realpath(path)) for path in older} - {*files}
    if missing:
        raise ChangelogArchiveError(
            "git ignores these files, so the release commit would lose the releases "
            f"in them: {', '.join(map(visible, sorted(missing)))}. Take that rule out "
            "of the settings of git."
        )
    return files


def _names_at(commit: str, changelog_path: str) -> list[str]:
    folder = os.path.join(os.path.dirname(changelog_path), FOLDER, "")
    listed = _listed("ls-tree", "--name-only", commit, "--", folder)
    return [os.path.basename(path) for path in listed]


def every_version(
    commit: str, changelog_path: str, named: list[SemVer]
) -> list[SemVer]:
    """
    Args:
        commit: a commit of the main branch.
        changelog_path: the changelog of the repository.
        named: every version that its text in that commit names.

    Returns:
        The version of every release there, also of those that have moved into a file
        of their own.
    """
    older = map(version_in, archived(_names_at(commit, changelog_path)))
    return [
        *named,
        *(SemVer.parse(version) for version in older if is_semver_tag(version)),
    ]


def refuse_form_at(commit: str, changelog_path: str, text: str) -> None:
    """
    Args:
        commit: the commit that is to get the tag.
        changelog_path: the changelog of the repository.
        text: the text of the newest release there, which the tag gets.

    Raises:
        ChangelogFormError: the commit has a folder for older releases, and the text
            does not have the form that goes with it.
    """
    if not _names_at(commit, changelog_path):
        return
    findings = form_findings(text)
    if findings:
        raise ChangelogFormError(
            f"{refusal_of(findings)}\nCorrect the entry in CHANGELOG.md through a pull "
            "request."
        )
