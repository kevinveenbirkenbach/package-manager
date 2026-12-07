from __future__ import annotations

from importlib import metadata
from pathlib import Path

import pkgmgr
from pkgmgr.core.version.source import read_pyproject_version

FEATURES = ("release-cwd",)


def own_version(package_file: str) -> str:
    """
    Args:
        package_file: the __file__ of the running pkgmgr package.

    Returns:
        The version of the running pkgmgr: from the pyproject.toml of its
        source tree when it runs from one, else from the distribution that
        ships the package.

    Raises:
        LookupError: neither names a version.
    """
    source_tree = Path(package_file).resolve().parents[2]
    if (source_tree / "pyproject.toml").is_file():
        version = read_pyproject_version(str(source_tree))
    else:
        shipped = metadata.packages_distributions().get(pkgmgr.__name__, [])
        version = metadata.version(shipped[0]) if shipped else None
    if not version:
        raise LookupError(
            f"pkgmgr finds no own version: no readable pyproject.toml in "
            f"{source_tree} and no installed distribution ships {pkgmgr.__name__}"
        )
    return version
