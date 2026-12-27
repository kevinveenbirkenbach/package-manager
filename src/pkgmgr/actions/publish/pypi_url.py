from __future__ import annotations

import re
from urllib.parse import urlparse

from pkgmgr.core.version.installed import canonical_name

from .types import PyPITarget

HOSTS = ("pypi.org", "test.pypi.org")


def parse_pypi_project_url(url: str) -> PyPITarget | None:
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return None
    host = parsed.netloc.lower()
    kind, _, rest = parsed.path.strip("/").partition("/")
    project = rest.lstrip("/").partition("/")[0]
    if host in HOSTS and kind == "project" and project:
        return PyPITarget(host=host, project=project)
    return None


def belongs_to(artifact: str, project: str) -> bool:
    """
    Args:
        artifact: the file name of a wheel or a source archive.
        project: the name of a PyPI project.

    Returns:
        Whether PyPI files the artifact under that project; it takes each run of
        "-", "_" and "." for the same character and ignores case.
    """
    wheel = artifact.endswith(".whl")
    name = artifact.partition("-")[0] if wheel else artifact.rpartition("-")[0]
    return canonical_name(name) == canonical_name(project)


def has_version(artifact: str, tag: str) -> bool:
    """
    Args:
        artifact: the file name of a wheel or a source archive.
        tag: a version tag such as v1.2.0.

    Returns:
        Whether the artifact is of that version, also when its number leaves out
        zeros at the end, as 1.2 does.
    """
    wheel = artifact.endswith(".whl")
    after = artifact.partition("-")[2] if wheel else artifact.rpartition("-")[2]
    found = re.match(r"\d+(\.\d+)*(?=-|\.tar\.gz$|\.zip$)", after, re.ASCII)
    numbers = [*map(int, found.group().split("."))] if found else []
    wanted = [*map(int, tag.removeprefix("v").split("."))]
    size = max(len(numbers), len(wanted))
    filled = [[*known, *[0] * (size - len(known))] for known in (numbers, wanted)]
    return bool(numbers) and filled[0] == filled[1]
