from __future__ import annotations

import re
from urllib.parse import urlparse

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


def _key(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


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
    return _key(name) == _key(project)
