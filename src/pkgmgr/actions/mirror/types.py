from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pkgmgr.core.git.urls import is_git_remote_url

Repository = dict[str, Any]
MirrorMap = dict[str, str]


def git_mirrors_only(mirrors: MirrorMap) -> MirrorMap:
    return {name: url for name, url in mirrors.items() if is_git_remote_url(url)}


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
        if is_git_remote_url(config.get(name, "")) and not is_git_remote_url(url)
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
