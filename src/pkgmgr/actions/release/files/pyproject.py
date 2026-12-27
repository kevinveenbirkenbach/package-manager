from __future__ import annotations

import os
import re
from collections.abc import Sequence

try:
    import tomllib
except ImportError:
    import tomli as tomllib  # type: ignore

from pkgmgr.core.text import visible
from pkgmgr.core.version.source import dynamic_version_source, version_literal

from .textfile import write_text


def update_module_version(
    path: str, name: str, new_version: str, preview: bool
) -> None:
    """
    Args:
        path: the module file that holds the version literal.
        name: the attribute assigned the version, e.g. __version__.
        new_version: the version to write.
        preview: print the change instead of writing it.

    Raises:
        RuntimeError: the file holds no `name = "..."` literal.
    """
    with open(path, encoding="utf-8") as f:
        content = f.read()
    new_content, count = version_literal(name).subn(
        lambda mm: f"{mm.group(1)}{new_version}{mm.group(3)}", content, count=1
    )
    if count == 0:
        raise RuntimeError(f"Missing {visible(name)} literal in {visible(path)}")
    if preview:
        print(
            f"[PREVIEW] Would update {visible(name)} in {visible(path)} to {new_version}"
        )
        return
    write_text(path, new_content)
    print(f"Updated {visible(name)} in {visible(path)} to {new_version}")


def version_module(pyproject_path: str, deleted: Sequence[str] = ()) -> str | None:
    """
    Args:
        pyproject_path: the pyproject.toml of a repository.
        deleted: files that count as if they were still there.

    Returns:
        The module file that holds the version when pyproject.toml reads it
        from there, else None.
    """
    try:
        with open(pyproject_path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    source = dynamic_version_source(
        pyproject_path,
        data,
        lambda path: os.path.isfile(path) or os.path.relpath(path) in deleted,
    )
    return source[0] if source else None


def update_pyproject_version(
    pyproject_path: str, new_version: str, preview: bool = False
) -> None:
    """
    Args:
        pyproject_path: the pyproject.toml of a repository.
        new_version: the version to write.
        preview: print the change instead of writing it.

    Raises:
        OSError: the file cannot be read or written.
        RuntimeError: it is no TOML, or it has no place for the version.
    """
    if not os.path.exists(pyproject_path):
        print(f"[INFO] pyproject.toml not found at: {pyproject_path}, skipping.")
        return

    try:
        with open(pyproject_path, encoding="utf-8") as f:
            content = f.read()
        data = tomllib.loads(content)
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise RuntimeError(f"{pyproject_path} is no valid TOML: {exc}") from exc

    project = data.get("project")
    source = dynamic_version_source(pyproject_path, data, os.path.isfile)
    if source is not None:
        update_module_version(*source, new_version, preview)
        return
    if project is None or "version" in project.get("dynamic", []):
        print("[INFO] pyproject.toml declares no static version, skipping.")
        return

    m = re.search(r"(?ms)^\s*\[project\]\s*$.*?(?=^\s*\[|\Z)", content)
    if not m:
        raise RuntimeError("Missing [project] section in pyproject.toml")

    project_block = m.group(0)
    ver_pat = r'(?m)^(\s*version\s*=\s*")([^"]+)(")[ \t]*$'

    new_block, count = re.subn(
        ver_pat,
        lambda mm: f"{mm.group(1)}{new_version}{mm.group(3)}",
        project_block,
    )
    if count == 0:
        raise RuntimeError("Missing version key in [project] section")

    new_content = content[: m.start()] + new_block + content[m.end() :]

    if preview:
        print(f"[PREVIEW] Would update pyproject.toml version to {new_version}")
        return

    write_text(pyproject_path, new_content)

    print(f"Updated pyproject.toml version to {new_version}")
