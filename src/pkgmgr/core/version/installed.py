from __future__ import annotations

import contextlib
import json
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import cache

NixRunner = Callable[[tuple[str, ...]], tuple[int, str, str]]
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


def canonical_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", (name or "").strip()).lower()


def _unique_candidates(names: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for n in names:
        if not n:
            continue
        key = canonical_name(n)
        if key in seen:
            continue
        seen.add(key)
        out.append(n)
    return out


def get_installed_python_version(*candidates: str) -> InstalledVersion | None:
    """
    Detect installed Python package version in the CURRENT Python environment
    by an exact normalized match using importlib.metadata.version().
    """
    try:
        from importlib import metadata as importlib_metadata
    except ImportError:
        return None

    candidates = _unique_candidates(candidates)

    expanded: list[str] = []
    for c in candidates:
        n = canonical_name(c)
        expanded.extend([c, n, n.replace("-", "_"), n.replace("-", ".")])
    expanded = _unique_candidates(expanded)

    for name in expanded:
        try:
            version = importlib_metadata.version(name)
            return InstalledVersion(name=name, version=version)
        except importlib_metadata.PackageNotFoundError:
            continue

    return None


def _run_nix(args: Sequence[str]) -> tuple[int, str, str]:
    p = subprocess.run(
        args,
        capture_output=True,
        text=True,
        check=False,
    )
    return p.returncode, p.stdout or "", p.stderr or ""


def remembering_nix() -> NixRunner:
    """
    Returns:
        Runs a nix command line and gives (exit code, stdout, stderr); the same
        line runs only once.
    """
    return cache(_run_nix)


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
    *candidates: str, run_nix: NixRunner | None = None
) -> InstalledVersion | None:
    """
    Detect installed version from the current Nix profile.

    Strategy:
      1) JSON output (exact normalized match)
      2) Text fallback (substring)

    Args:
        candidates: package names to look for.
        run_nix: runs the nix commands; None runs each of them anew.

    Returns:
        The first match, or None.
    """
    if shutil.which("nix") is None:
        return None

    candidates = _unique_candidates(candidates)
    if not candidates:
        return None

    norm_candidates = {canonical_name(c) for c in candidates}
    run_nix = run_nix or _run_nix

    rc, out, _ = run_nix(("nix", "profile", "list", "--json"))
    if rc == 0 and out.strip():
        with contextlib.suppress(json.JSONDecodeError, AttributeError):
            found = _from_profile_json(out, norm_candidates)
            if found:
                return found

    rc, out, _ = run_nix(("nix", "profile", "list"))
    if rc != 0:
        return None
    lines = ANSI_ESCAPE.sub("", out).splitlines()
    found_in = (_from_profile_line(line, norm_candidates) for line in lines)
    return next(filter(None, found_in), None)


def _version_after(path: str, name: str) -> str | None:
    rest = path.rstrip("/").rsplit("/", 1)[-1].partition("-")[2]
    for index, char in enumerate(rest):
        if char != "-" or canonical_name(rest[:index]) != canonical_name(name):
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
        found = _element_version(name, elem) if canonical_name(name) in wanted else None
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
