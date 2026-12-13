from __future__ import annotations

import os
from typing import Any

from pkgmgr.core.git.queries import get_config_value

from .config_writer import ConfigRepoWriter, _configured
from .git_bootstrap import GitBootstrapper
from .mirrors import MirrorBootstrapper
from .model import RepoParts
from .parser import parse_identifier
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


def _unoccupied(planner: CreateRepoPlanner) -> CreateRepoPlanner:
    """
    Args:
        planner: the plan whose repo_dir create would write into.

    Returns:
        The planner, when repo_dir is missing or an empty directory.

    Raises:
        SystemExit: when repo_dir exists and is no empty directory.
    """
    repo_dir = planner.repo_dir
    try:
        unoccupied = not os.path.lexists(repo_dir) or (
            os.path.isdir(repo_dir) and not os.listdir(repo_dir)
        )
    except FileNotFoundError:
        unoccupied = True
    if not unoccupied:
        raise SystemExit(
            f"[ERROR] Target '{repo_dir}' already exists and is not an empty "
            "directory. Refusing to create a repository there."
        )
    return planner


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
        self, planner: CreateRepoPlanner, identifier: str, preview: bool
    ) -> None:
        """
        Args:
            planner: Plan of the repository being created.
            identifier: The identifier as given, for the refusal message.
            preview: Print instead of writing.

        Raises:
            SystemExit: When a template output appeared after the target
                check; the existing file is left untouched.
        """
        try:
            self.templates.render(
                repo_dir=planner.repo_dir,
                context=planner.template_context(
                    author_name=get_config_value("user.name") or "Unknown Author",
                    author_email=get_config_value("user.email")
                    or "unknown@example.invalid",
                ),
                preview=preview,
            )
        except FileExistsError as error:
            raise SystemExit(
                f"[ERROR] {identifier} was not completed: {error}. The template "
                "output appeared after the target check and was left untouched."
            ) from error

    def run(
        self,
        *,
        identifier: str,
        preview: bool,
        remote: bool,
    ) -> None:
        parts = _port_configured(
            parse_identifier(identifier),
            self.config_merged.get("repositories", []),
            identifier,
        )

        base_dir = self.config_merged.get("directories", {}).get(
            "repositories", "~/Repositories"
        )

        planner = _unoccupied(CreateRepoPlanner(parts, base_dir))

        writer = ConfigRepoWriter(
            config_merged=self.config_merged,
            user_config_path=self.user_config_path,
            bin_dir=self.bin_dir,
        )

        repo = writer.ensure_repo_entry(
            host=parts.host,
            port=parts.port,
            owner=parts.owner,
            name=parts.name,
            homepage=planner.homepage,
            preview=preview,
        )

        if preview:
            print(f"[Preview] Would ensure directory exists: {planner.repo_dir}")
        else:
            os.makedirs(planner.repo_dir, exist_ok=True)

        self._render(planner, identifier, preview)
        self.git.init_repo(planner.repo_dir, preview=preview)

        self.mirrors.write_defaults(
            repo_dir=planner.repo_dir,
            primary=planner.primary_remote,
            name=parts.name,
            preview=preview,
        )

        self.mirrors.setup(
            repo=repo,
            repositories_base_dir=os.path.expanduser(base_dir),
            all_repos=self.config_merged.get("repositories", []),
            preview=preview,
            remote=remote,
        )

        if remote:
            self.git.push_default_branch(planner.repo_dir, preview=preview)
