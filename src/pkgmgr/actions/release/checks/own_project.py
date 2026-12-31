from __future__ import annotations

import tomllib

from pkgmgr.actions.publish.types import PyPITarget
from pkgmgr.actions.publish.workflow import pypi_target
from pkgmgr.core.text import visible
from pkgmgr.core.version.installed import canonical_name

from ..options import ReleaseOptions
from ..versioning import text_at


def refuse_other_project(
    target: PyPITarget | None, commit: str, pyproject_path: str
) -> None:
    """
    Args:
        target: the PyPI project that a MIRRORS file names, None when no package
            goes out.
        commit: the commit whose package goes there, HEAD before a release that
            makes one of its own, empty for what is staged.
        pyproject_path: the file that names the project of the package.

    Raises:
        RuntimeError: that file is not valid, or names another project, so the
            upload would be refused once the tag is out.
    """
    if target is None:
        return
    try:
        declared = tomllib.loads(text_at(commit, pyproject_path))
    except ValueError as exc:
        raise RuntimeError(f"pyproject.toml is not valid: {exc}.") from exc
    name = (declared.get("project") or {}).get("name")
    if name and canonical_name(str(name)) != canonical_name(target.project):
        raise RuntimeError(
            f"MIRRORS names the PyPI project {target.project}, and pyproject.toml "
            f"{visible(str(name))}. Both have to name the same one."
        )


def refuse_own_other_project(options: ReleaseOptions) -> None:
    """
    Args:
        options: a release of the commit that is checked out, or a prepared one,
            for which the staged files count.

    Raises:
        RuntimeError: as refuse_other_project raises it, or the MIRRORS file of the
            checkout cannot be used.
    """
    target = None if options.no_publish else pypi_target(".")
    commit = "" if options.prepare else "HEAD"
    refuse_other_project(target, commit, options.pyproject_path)
