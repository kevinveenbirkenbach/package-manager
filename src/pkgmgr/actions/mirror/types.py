from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pkgmgr.core.git.urls import (
    is_git_remote_url,
    looks_like_git_remote,
    redact_urls,
)
from pkgmgr.core.text import visible

Repository = dict[str, Any]
MirrorMap = dict[str, str]


class UnclearAddressError(RuntimeError):
    """A git address of a mirror that does not clearly name one server."""


def git_mirrors_only(mirrors: MirrorMap) -> MirrorMap:
    """
    Args:
        mirrors: names with their addresses.

    Returns:
        Those that are git remotes.

    Raises:
        UnclearAddressError: One is meant as a git remote, but does not clearly
            name one server. Left out unseen, another repository would take its
            place.
    """
    chosen = {n: url for n, url in mirrors.items() if looks_like_git_remote(url)}
    for name, url in chosen.items():
        if not is_git_remote_url(url):
            raise UnclearAddressError(
                f"mirror {visible(name)}: {visible(redact_urls(url))} does not clearly "
                "name one server, so nothing was done with it. Use the plain form "
                "'git@HOST:OWNER/NAME.git' or 'https://HOST/OWNER/NAME.git', and "
                "write a host with other letters than a to z in its 'xn--' form."
            )
    return chosen


def overlay_file(config: MirrorMap, file: MirrorMap) -> MirrorMap:
    """
    Args:
        config: the mirrors that the user's config declares.
        file: the mirrors of the MIRRORS file, which is part of the repository.

    Returns:
        Both, where the file wins on the same name, but never takes away a git
        mirror of the config by giving its name to something else.
    """
    kept = {
        name
        for name, url in file.items()
        if looks_like_git_remote(config.get(name, "")) and not is_git_remote_url(url)
    }
    return {**config, **{n: url for n, url in file.items() if n not in kept}}


@dataclass(frozen=True)
class RepoMirrorContext:
    """
    Bundle mirror-related information for a single repository.
    """

    identifier: str
    repo_dir: str
    config_mirrors: MirrorMap
    file_mirrors: MirrorMap

    @property
    def resolved_mirrors(self) -> MirrorMap:
        return overlay_file(self.config_mirrors, self.file_mirrors)

    @property
    def used_file_mirrors(self) -> MirrorMap:
        """
        Returns:
            The mirrors of the MIRRORS file, without those whose name keeps the
            git address of the config.
        """
        used = self.resolved_mirrors
        return {n: url for n, url in self.file_mirrors.items() if used[n] == url}
