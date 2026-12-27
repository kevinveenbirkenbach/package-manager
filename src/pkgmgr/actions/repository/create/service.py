from __future__ import annotations

import os
from functools import partial
from typing import Any

from pkgmgr.actions.repository.clone import foreign_folder
from pkgmgr.core.git.queries import get_config_value

from .config_writer import ConfigRepoWriter, _configured
from .git_bootstrap import GitBootstrapper, refuse_wrong_checked_out_branch
from .marker import begin, finish, unfinished
from .mirrors import MirrorBootstrapper
from .model import RepoParts
from .parser import ensure_valid_repo_name, parse_identifier
from .planner import CreateRepoPlanner
from .templates import TemplateRenderer


def _port_configured(
    parts: RepoParts, repositories: list[dict[str, Any]], identifier: str
) -> RepoParts:
    """
    Args:
        parts: the parsed identifier.
        repositories: the merged configuration's repository entries.
        identifier: the identifier as given, for the refusal message.

    Returns:
        The parts, when they carry no port or a config entry exists for them.

    Raises:
        SystemExit: when the identifier has a port and no config entry; the
            checkout path leaves the port out.
    """
    if parts.port and (
        _configured(repositories, parts.host, parts.port, parts.owner, parts.name)
        is None
    ):
        raise SystemExit(
            f"[ERROR] {identifier} has a port but no config entry. The checkout "
            "path leaves the port out, so it would share the directory of the "
            "same repository on the default port. Add its config entry first."
        )
    return parts


def _resume(planner: CreateRepoPlanner) -> bool:
    """
    Args:
        planner: the plan whose repo_dir create would write into.

    Returns:
        False when repo_dir is missing or an empty directory, True when it
        holds the marker of an interrupted create.

    Raises:
        SystemExit: when repo_dir belongs to another user, when it exists,
            is no empty directory and holds no marker, or a resumed create
            has another branch checked out while main exists.
    """
    repo_dir = planner.repo_dir
    foreign = foreign_folder(repo_dir)
    if foreign:
        raise SystemExit(f"[ERROR] A repository needs a folder of your own: {foreign}")
    try:
        unoccupied = not os.path.lexists(repo_dir) or (
            os.path.isdir(repo_dir) and not os.listdir(repo_dir)
        )
    except FileNotFoundError:
        unoccupied = True
    if unoccupied:
        return False
    if os.path.isdir(repo_dir) and unfinished(repo_dir):
        refuse_wrong_checked_out_branch(repo_dir)
        print(f"[INFO] Resuming the interrupted create in '{repo_dir}'.")
        return True
    raise SystemExit(
        f"[ERROR] Target '{repo_dir}' already exists and is not an empty "
        "directory. Refusing to create a repository there."
    )


def _conclude(repo_dir: str, identifier: str, done: bool) -> None:
    """
    Args:
        repo_dir: the create target holding the marker.
        identifier: the identifier as given, for the resume hint.
        done: whether the commit and, when asked for, the push succeeded.
    """
    if done:
        finish(repo_dir)
        return
    print(
        f"[WARN] {identifier} is not finished; run the same create again to resume it."
    )


class CreateRepoService:
    def __init__(
        self,
        *,
        config_merged: dict[str, Any],
        user_config_path: str,
        bin_dir: str,
    ):
        self.config_merged = config_merged
        self.user_config_path = user_config_path
        self.bin_dir = bin_dir

        self.templates = TemplateRenderer()
        self.git = GitBootstrapper()
        self.mirrors = MirrorBootstrapper()

    def _render(
        self,
        planner: CreateRepoPlanner,
        identifier: str,
        preview: bool,
        resume: bool,
    ) -> None:
        """
        Args:
            planner: Plan of the repository being created.
            identifier: The identifier as given, for the refusal message.
            preview: Print instead of writing.
            resume: Keep the outputs an interrupted create already wrote.

        Raises:
            SystemExit: When a template output appeared after the target
                check; the existing file is left untouched and the marker
                removed, so a rerun refuses the directory.
        """
        author = partial(get_config_value, cwd=os.sep)
        try:
            self.templates.render(
                repo_dir=planner.repo_dir,
                context=planner.template_context(
                    author_name=author("user.name") or "Unknown Author",
                    author_email=author("user.email") or "unknown@example.invalid",
                ),
                preview=preview,
                resume=resume,
            )
        except FileExistsError as error:
            if unfinished(planner.repo_dir):
                finish(planner.repo_dir)
            raise SystemExit(
                f"[ERROR] {identifier} was not completed: {error}. The template "
                "output appeared after the target check and was left untouched."
            ) from error

    def _entry(
        self, parts: RepoParts, planner: CreateRepoPlanner, preview: bool
    ) -> dict[str, Any]:
        """
        Args:
            parts: the parsed identifier.
            planner: the plan carrying the homepage.
            preview: print instead of saving.

        Returns:
            The repository's config entry, saved when it was missing.
        """
        return ConfigRepoWriter(
            config_merged=self.config_merged,
            user_config_path=self.user_config_path,
            bin_dir=self.bin_dir,
        ).ensure_repo_entry(
            host=parts.host,
            port=parts.port,
            owner=parts.owner,
            name=parts.name,
            homepage=planner.homepage,
            preview=preview,
        )

    def run(
        self,
        *,
        identifier: str,
        preview: bool,
        remote: bool,
    ) -> None:
        named = parse_identifier(identifier)
        ensure_valid_repo_name(named.name)
        parts = _port_configured(
            named, self.config_merged.get("repositories", []), identifier
        )

        base_dir = self.config_merged.get("directories", {}).get(
            "repositories", "~/Repositories"
        )

        planner = CreateRepoPlanner(parts, base_dir)
        resume = _resume(planner)
        if not preview:
            begin(planner.repo_dir)

        repo = self._entry(parts, planner, preview)

        if preview:
            print(f"[Preview] Would ensure directory exists: {planner.repo_dir}")

        self._render(planner, identifier, preview, resume)
        self.mirrors.write_defaults(
            repo_dir=planner.repo_dir,
            primary=planner.primary_remote,
            name=parts.name,
            preview=preview,
        )
        committed = self.git.init_repo(planner.repo_dir, preview=preview)

        agreed = self.mirrors.setup(
            repo=repo,
            repositories_base_dir=os.path.expanduser(base_dir),
            all_repos=self.config_merged.get("repositories", []),
            preview=preview,
            remote=remote,
        )

        done = committed and (
            not remote
            or (
                agreed
                and self.git.push_default_branch(planner.repo_dir, preview=preview)
            )
        )
        if not preview:
            _conclude(planner.repo_dir, identifier, done)
