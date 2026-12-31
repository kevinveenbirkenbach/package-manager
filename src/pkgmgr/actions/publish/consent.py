from __future__ import annotations

from pkgmgr.actions.mirror.io import load_config_mirrors
from pkgmgr.actions.mirror.types import Repository
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.version.installed import canonical_name

from .git_tags import head_semver_tags
from .pypi_url import parse_pypi_project_url
from .types import PublishError, PyPITarget
from .workflow import pypi_target


class ProjectNotChosenError(PublishError):
    pass


def _in_config(repo: Repository, target: PyPITarget) -> bool:
    found = map(parse_pypi_project_url, load_config_mirrors(repo).values())
    wanted = (target.host, canonical_name(target.project))
    return any(t and (t.host, canonical_name(t.project)) == wanted for t in found)


def ensure_chosen_project(
    repo: Repository,
    repo_dir: str,
    identifier: str,
    *,
    can_ask: bool,
    preview: bool,
) -> None:
    """
    Args:
        repo: the config entry of a repository that was not picked by its name.
        repo_dir: its checkout.
        identifier: its name in the output.
        can_ask: whether somebody may be asked.
        preview: only say what would be asked, and go on as after a yes.

    Raises:
        MirrorsFileError: As pypi_target raises it.
        ProjectNotChosenError: As ensure_chosen_target raises it.
    """
    target = pypi_target(repo_dir)
    if target is not None and head_semver_tags(cwd=repo_dir):
        ensure_chosen_target(repo, target, identifier, can_ask=can_ask, preview=preview)


def ensure_chosen_target(
    repo: Repository,
    target: PyPITarget,
    identifier: str,
    *,
    can_ask: bool,
    preview: bool,
) -> None:
    """
    Args:
        repo: as ensure_chosen_project takes it.
        target: the PyPI project that its MIRRORS file names.
        identifier: as ensure_chosen_project takes it.
        can_ask: as ensure_chosen_project takes it.
        preview: as ensure_chosen_project takes it.

    Raises:
        ProjectNotChosenError: It would be built and uploaded, but its config entry
            does not name that project, and nobody said yes.
    """
    if _in_config(repo, target):
        return
    project = f"{target.project} on {target.host}"
    question = f"Build {identifier} and upload it to {project}?"
    if preview:
        print(f"[PREVIEW] Would ask: {question}")
        return
    if can_ask:
        print(
            f"Only the MIRRORS file of {identifier} names the PyPI project {project}. "
            "Everybody who can change the repository can change that file, and "
            "building it runs its code."
        )
        if confirmed(question):
            return
    raise ProjectNotChosenError(
        f"not published without a yes, because only its MIRRORS file names {project}. "
        "To take that into your own config, run "
        f"'pkgmgr mirror merge file config {identifier}'."
    )
