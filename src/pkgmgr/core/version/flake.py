from __future__ import annotations

import os
import re
from collections import defaultdict

from pkgmgr.core.repository.package_name import resolve_package_name
from pkgmgr.core.repository.paths import resolve_repo_paths

from .installed import canonical_name
from .source import read_pyproject_project_name

_VERSION_SUFFIX = re.compile(r"-\$\{[^}]*\}$")
_TOKEN = re.compile(
    r"""
    (?<![\w.-]) p?name  \s* = \s* "(?P<name>[^"]*)"
    | (?<![\w.-]) version \s* = \s* "(?P<version>[^"]+)"
    | (?P<open>\{) | (?P<close>\})
    | "(?:\\.|[^"\\])*" | ''(?:''[$\\]|'''|'(?!')|[^'])*''
    | \#[^\n]* | /\*.*?\*/
    """,
    re.VERBOSE | re.DOTALL,
)


def _version_assignments(text: str) -> list[tuple[re.Match[str], list[str]]]:
    """
    Args:
        text: the content of a flake.nix.

    Returns:
        Every version assignment outside of texts and comments, with the package
        names that the same { ... } gives, not those of a block inside it. A name
        that is put together from a variable is none.
    """
    names: dict[int, list[str]] = defaultdict(list)
    versions = []
    blocks = [-1]
    for token in _TOKEN.finditer(text):
        if token["open"]:
            blocks.append(token.start())
        elif token["close"] and blocks[1:]:
            blocks.pop()
        elif token["name"]:
            name = _VERSION_SUFFIX.sub("", token["name"])
            if "${" not in name:
                names[blocks[-1]].append(name)
        elif token["version"]:
            versions.append((token, blocks[-1]))
    return [(version, names[block]) for version, block in versions]


def own_versions(text: str, repo_dir: str) -> list[re.Match[str]]:
    """
    Args:
        text: the content of a flake.nix.
        repo_dir: the repository it belongs to.

    Returns:
        The version assignments of the repository's own package, the version in
        the group "version": those in a block without a package name, and those
        whose name is that of pyproject.toml, of the packaging files or of the
        folder. All of them when pyproject.toml names no project.
    """
    found = _version_assignments(text)
    project = read_pyproject_project_name(repo_dir)
    if project is None:
        return [version for version, _ in found]
    paths = resolve_repo_paths(repo_dir)
    folder = os.path.basename(os.path.abspath(repo_dir))
    own = {canonical_name(n) for n in (project, resolve_package_name(paths), folder)}
    return [
        version
        for version, names in found
        if not names or not own.isdisjoint(map(canonical_name, names))
    ]


def read_flake_version(repo_dir: str) -> str | None:
    """
    Args:
        repo_dir: the checkout.

    Returns:
        The version that its flake.nix gives the repository's own package; None
        when it gives none, or when the file cannot be read.
    """
    path = resolve_repo_paths(repo_dir).flake_nix
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            found = own_versions(f.read(), repo_dir)
    except (OSError, UnicodeDecodeError):
        return None
    return found[0]["version"].strip() or None if found else None
