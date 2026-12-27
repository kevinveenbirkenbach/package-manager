from __future__ import annotations

import os
from typing import Any

from pkgmgr.actions.mirror.io import write_mirrors_file
from pkgmgr.actions.mirror.setup_cmd import setup_mirrors

Repository = dict[str, Any]


class MirrorBootstrapper:
    """
    MIRRORS is the single source of truth.

    Defaults are written to MIRRORS and mirror setup derives
    git remotes exclusively from that file (git URLs only).
    """

    def write_defaults(
        self,
        *,
        repo_dir: str,
        primary: str,
        name: str,
        preview: bool,
    ) -> None:
        """
        Args:
            repo_dir: the new repository; a MIRRORS file in it, which only an
                interrupted create can have written, is kept.
            primary: its primary remote URL.
            name: the repository name, for the PyPI mirror.
            preview: print instead of writing.
        """
        if os.path.lexists(os.path.join(repo_dir, "MIRRORS")):
            return
        mirrors = {
            primary,
            f"https://pypi.org/project/{name}/",
        }
        write_mirrors_file(repo_dir, mirrors, preview=preview)

    def setup(
        self,
        *,
        repo: Repository,
        repositories_base_dir: str,
        all_repos: list[Repository],
        preview: bool,
        remote: bool,
    ) -> bool:
        """
        Args:
            repo: the new repository's config entry. It gets no mirrors here,
                because the MIRRORS file is the only source of them.
            repositories_base_dir: the directory of all checkouts.
            all_repos: every configured repository.
            preview: change nothing and connect to nothing.
            remote: also create the repository at its server.

        Returns:
            Whether the user agreed and everything was done.
        """
        return setup_mirrors(
            selected_repos=[repo],
            repositories_base_dir=repositories_base_dir,
            all_repos=all_repos,
            preview=preview,
            local=True,
            remote=True,
            ensure_remote=remote,
        )
