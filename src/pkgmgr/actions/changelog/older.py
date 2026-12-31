from __future__ import annotations

import os
from collections.abc import Callable

from pkgmgr.core.text import visible

from .entries import FOLDER, LIST, Entry, archived, split
from .refusals import refuse_loss

KEPT = 7
_TITLE = "## Older Releases"


def folder_beside(changelog_path: str) -> str | None:
    """
    Args:
        changelog_path: the changelog of a repository.

    Returns:
        Its folder for older releases, None when it has none and so keeps every
        release in the changelog.
    """
    folder = os.path.join(os.path.dirname(changelog_path), FOLDER)
    return folder if os.path.isdir(folder) else None


def older_releases(folder: str, changelog: str, kept: int) -> list[Entry]:
    """
    Args:
        folder: the folder for older releases.
        changelog: the text of the changelog.
        kept: how many releases stay in it.

    Returns:
        The releases that move into the folder.

    Raises:
        ChangelogArchiveError: one of them cannot get a file of its own, or something
            else would get lost with them.
    """
    refuse_loss(folder, changelog, kept)
    return split(changelog)[1][kept:]


def _with_list(changelog: str, names: list[str]) -> str:
    """
    Args:
        changelog: the text of the changelog.
        names: the files with a release, the highest version first.

    Returns:
        Its newest releases, and below them the list of the older ones and the
        addresses of its links.
    """
    head, entries, links = split(changelog)
    text = head + "".join(entry.text for entry in entries[:KEPT])
    listed = [f"- [{name}](docs/changelog/{name})" for name in names]
    blocks = [text.rstrip(), *([_TITLE, "\n".join(listed)] if listed else [])]
    return "\n\n".join([*blocks, *(["\n".join(links)] if links else [])]) + "\n"


def move_older(
    changelog_path: str,
    changelog: str,
    preview: bool,
    write: Callable[[str, str], None],
) -> str:
    """
    Args:
        changelog_path: the changelog of a repository.
        changelog: the text it gets, with every release.
        preview: only print what would move.
        write: puts a text into a new file, by its path.

    Returns:
        That text with the newest releases and the list of the older ones, each of
        which has a file of its own by now. A repository without the folder for them
        gets it back as it is.

    Raises:
        ChangelogArchiveError: as older_releases raises it; nothing moved.
    """
    folder = folder_beside(changelog_path)
    if folder is None:
        return changelog
    older = older_releases(folder, changelog, KEPT)
    pages = {entry.file_name(): entry.page() for entry in older}
    names = archived({*os.listdir(folder), *pages})
    if not (names or LIST.search(changelog)):
        return changelog
    if pages:
        says = "[PREVIEW] Would move" if preview else "Moved"
        print(
            f"{says} {len(pages)} older release(s) to {visible(folder)}: {', '.join(pages)}"
        )
    for name, page in pages.items():
        path = os.path.join(folder, name)
        if not preview and not os.path.exists(path):
            write(path, page)
    return _with_list(changelog, names)
