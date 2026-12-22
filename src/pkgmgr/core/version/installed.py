from __future__ import annotations

import contextlib
import json
import re
import shutil
import subprocess
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache, cached_property
from typing import Any

ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
STORE_VERSION = re.compile(
    r"[0-9][A-Za-z0-9+._]*(?:(?:-[A-Za-z+._]+)*-[A-Za-z+._]*[0-9][A-Za-z0-9+._]*)*"
)
OUTPUT_SUFFIX = re.compile(r"-[A-Za-z]+$")


@dataclass(frozen=True)
class InstalledVersion:
    """
    Represents a resolved installed version and the matched name.
    """

    name: str
    version: str


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", (name or "").strip()).lower()


def _unique_candidates(names: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for n in names:
        if not n:
            continue
        key = _normalize(n)
        if key in seen:
            continue
        seen.add(key)
        out.append(n)
    return out


def _distribution_names(dist: Any) -> tuple[str, str]:
    name = dist.metadata.get("Name", "") or ""
    return name, _normalize(name)


class InstalledEnvironment:
    """
    The current Python environment and Nix profile, each part read when first
    asked for and then kept, so many lookups cost one read.

    Attributes:
        run_nix: runs one nix command line and returns (exit code, stdout,
            stderr).
        distribution_names: a distribution's name as given and normalized.
    """

    def __init__(self) -> None:
        self.run_nix = cache(_run_nix)
        self.distribution_names = cache(_distribution_names)

    @cached_property
    def distributions(self) -> list[Any]:
        from importlib import metadata as importlib_metadata

        return list(importlib_metadata.distributions())


def get_installed_python_version(
    *candidates: str, environment: InstalledEnvironment | None = None
) -> InstalledVersion | None:
    """
    Detect installed Python package version in the CURRENT Python environment.

    Strategy:
      1) Exact normalized match using importlib.metadata.version()
      2) Substring fallback by scanning installed distributions

    Args:
        candidates: distribution names to look for, best first.
        environment: the environment to scan; a new one when None.

    Returns:
        The first match, or None.
    """
    environment = environment or InstalledEnvironment()
    try:
        from importlib import metadata as importlib_metadata
    except ImportError:
        return None

    candidates = _unique_candidates(candidates)

    expanded: list[str] = []
    for c in candidates:
        n = _normalize(c)
        expanded.extend([c, n, n.replace("-", "_"), n.replace("-", ".")])
    expanded = _unique_candidates(expanded)

    # 1) Direct queries first (fast path)
    for name in expanded:
        try:
            version = importlib_metadata.version(name)
            return InstalledVersion(name=name, version=version)
        except importlib_metadata.PackageNotFoundError:
            continue

    # 2) Fallback: scan distributions (last resort)
    try:
        dists = environment.distributions
    except (OSError, ImportError):
        return None

    norm_candidates = {_normalize(c) for c in candidates}

    for dist in dists:
        dist_name, norm_dist = environment.distribution_names(dist)
        for c in norm_candidates:
            if c and (c in norm_dist or norm_dist in c):
                ver = getattr(dist, "version", None)
                if ver:
                    return InstalledVersion(name=dist_name, version=ver)

    return None


def _run_nix(args: Sequence[str]) -> tuple[int, str, str]:
    p = subprocess.run(
        args,
        capture_output=True,
        text=True,
        check=False,
    )
    return p.returncode, p.stdout or "", p.stderr or ""


def _extract_version_from_store_path(path: str) -> str | None:
    if not path:
        return None
    base = path.rstrip("/").split("/")[-1]
    if "-" not in base:
        return None
    tail = base.split("-")[-1]
    if re.fullmatch(r"\d+(\.\d+){0,3}([a-z0-9+._-]*)?", tail, re.IGNORECASE):
        return tail
    return None


def get_installed_nix_profile_version(
    *candidates: str, environment: InstalledEnvironment | None = None
) -> InstalledVersion | None:
    """
    Detect installed version from the current Nix profile.

    Strategy:
      1) JSON output (exact normalized match)
      2) Text fallback (substring)

    Args:
        candidates: package names to look for.
        environment: the environment whose profile is read; a new one when None.

    Returns:
        The first match, or None.
    """
    if shutil.which("nix") is None:
        return None

    candidates = _unique_candidates(candidates)
    if not candidates:
        return None

    norm_candidates = {_normalize(c) for c in candidates}
    environment = environment or InstalledEnvironment()

    rc, out, _ = environment.run_nix(("nix", "profile", "list", "--json"))
    if rc == 0 and out.strip():
        with contextlib.suppress(json.JSONDecodeError, AttributeError):
            found = _from_profile_json(out, norm_candidates)
            if found:
                return found

    rc, out, _ = environment.run_nix(("nix", "profile", "list"))
    if rc != 0:
        return None
    for line in ANSI_ESCAPE.sub("", out).splitlines():
        found = _from_profile_line(line, norm_candidates)
        if found:
            return found
    return None


def _version_after(path: str, name: str) -> str | None:
    rest = path.rstrip("/").rsplit("/", 1)[-1].partition("-")[2]
    for index, char in enumerate(rest):
        if char != "-" or _normalize(rest[:index]) != _normalize(name):
            continue
        version = rest[index + 1 :]
        for guess in (version, OUTPUT_SUFFIX.sub("", version)):
            if STORE_VERSION.fullmatch(guess):
                return guess
    return None


def _element_version(name: str, elem: dict) -> InstalledVersion | None:
    version = (elem.get("version") or "").strip()
    if version:
        return InstalledVersion(name=name, version=version)
    for store_path in elem.get("storePaths", []) or []:
        guess = _version_after(store_path, name) or _extract_version_from_store_path(
            store_path
        )
        if guess:
            return InstalledVersion(name=name, version=guess)
    return None


def _element_name(key: str, elem: dict) -> str:
    return (elem.get("name") or elem.get("pname") or key).strip()


def _from_profile_json(out: str, wanted: set[str]) -> InstalledVersion | None:
    data = json.loads(out)
    elements = data.get("elements") or data.get("items") or {}
    if not isinstance(elements, dict):
        return None
    for key, elem in elements.items():
        if not isinstance(elem, dict):
            continue
        name = _element_name(key, elem)
        found = _element_version(name, elem) if _normalize(name) in wanted else None
        if found:
            return found
    return None


def _from_profile_line(line: str, wanted: set[str]) -> InstalledVersion | None:
    for token in line.split():
        if not token.startswith("/nix/store/"):
            continue
        for name in sorted(wanted):
            version = _version_after(token, name)
            if version:
                return InstalledVersion(name=name, version=version)
    return None
